"""Sync user plan from RevenueCat entitlements."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import user_cache
from app.core.config import Settings
from app.core.log_text import log_safe
from app.exceptions import DomainError
from app.gateways import revenuecat_gateway
from app.models.orm import User
from app.modules.billing.entitlements import PAID_PLANS, PLANS, plan_from_entitlements
from app.repositories import users as users_repo

logger = logging.getLogger(__name__)


async def is_stale_rc_event(
    session: AsyncSession,
    app_user_id: str,
    event_timestamp_ms: int,
) -> bool:
    """True when *event_timestamp_ms* is older than the user's last RC event."""
    try:
        user_id = UUID(app_user_id)
    except ValueError:
        return False
    user = await users_repo.get_by_id(session, user_id)
    if user is None or user.rc_last_event_at_ms is None:
        return False
    return event_timestamp_ms < user.rc_last_event_at_ms


async def advance_rc_event_watermark(
    session: AsyncSession,
    app_user_id: str,
    event_timestamp_ms: int,
) -> None:
    """Move the per-user RC event watermark forward (never backward)."""
    try:
        user_id = UUID(app_user_id)
    except ValueError:
        return
    user = await users_repo.get_by_id(session, user_id)
    if user is None:
        return
    if user.rc_last_event_at_ms is not None and event_timestamp_ms <= user.rc_last_event_at_ms:
        return
    await users_repo.update(session, user, rc_last_event_at_ms=event_timestamp_ms)


def sandbox_purchases_count(settings: Settings, app_user_id: str | None) -> bool:
    """Whether a sandbox or test purchase grants this account its plan.

    Always in development. Elsewhere only for an account in
    ``revenuecat_sandbox_allowed_user_ids`` (``*``: every account, an App Review window):
    TestFlight, sandbox Apple IDs and Play license testers buy for free, and their purchase
    must not make a production account Pro.
    """
    if settings.environment.strip().lower() == "development":
        return True
    allowed = {item.strip() for item in settings.revenuecat_sandbox_allowed_user_ids}
    allowed.discard("")
    return "*" in allowed or (app_user_id or "").strip() in allowed


@dataclass(frozen=True, slots=True)
class PlanPeriod:
    """The paid period a plan is in: when it started (live talk's billing months count
    from it) and whether it is a free trial. ``FREE_PERIOD`` for no paid plan."""

    started_at: datetime | None
    trial: bool


FREE_PERIOD = PlanPeriod(started_at=None, trial=False)


@dataclass(frozen=True, slots=True)
class SubscriberPlan:
    """What RevenueCat's subscriber record grants now: the plan, and its period."""

    plan: str
    period: PlanPeriod


def _plan_from_revenuecat_payload(
    payload: dict[str, Any], settings: Settings, app_user_id: str
) -> SubscriberPlan:
    entitlement_id = settings.revenuecat_entitlement_id
    allow_sandbox = sandbox_purchases_count(settings, app_user_id)
    active = (
        {entitlement_id}
        if entitlement_id
        and revenuecat_gateway.entitlement_active(
            payload, entitlement_id, allow_sandbox=allow_sandbox
        )
        else set()
    )
    plan = plan_from_entitlements(active, settings)
    if plan not in PAID_PLANS:
        return SubscriberPlan(plan=plan, period=FREE_PERIOD)
    started_at, trial = revenuecat_gateway.entitlement_period(payload, entitlement_id)
    return SubscriberPlan(plan=plan, period=PlanPeriod(started_at=started_at, trial=trial))


async def resolve_plan_from_revenuecat(
    settings: Settings, app_user_id: str
) -> SubscriberPlan | None:
    """HTTP-only: the plan (``pro`` / ``free``) the subscriber API grants now, with its
    period, or None if the secret is missing or the fetch failed. Never defaults to a
    paid plan."""
    if not settings.revenuecat_secret_key.strip():
        return None
    payload = await revenuecat_gateway.fetch_subscriber(
        settings.revenuecat_secret_key,
        app_user_id,
    )
    if payload is None:
        return None
    return _plan_from_revenuecat_payload(payload, settings, app_user_id)


def _period_changes(user: User, period: PlanPeriod) -> dict[str, Any]:
    """The period columns *period* changes on *user*'s row (none when they hold it)."""
    changes: dict[str, Any] = {}
    if user.plan_period_started_at != period.started_at:
        changes["plan_period_started_at"] = period.started_at
    if user.plan_trial != period.trial:
        changes["plan_trial"] = period.trial
    return changes


class StoreUnreachableError(DomainError):
    """503 ``store_unreachable``: RevenueCat did not answer, so the plan is unknown."""

    status_code = 503
    default_code = "store_unreachable"


async def sync_user_plan_from_revenuecat(
    session: AsyncSession,
    user: User,
    settings: Settings,
) -> User:
    """The user with the plan RevenueCat grants now.

    A store that does not answer is a 503, not the unchanged user: after a purchase
    the phone then says the plan will update shortly instead of closing on "Free".
    """
    resolved = await resolve_plan_from_revenuecat(settings, str(user.id))
    if resolved is None:
        raise StoreUnreachableError("Couldn't reach the store to check your plan. Try again.")
    changes = _period_changes(user, resolved.period)
    if resolved.plan != user.plan:
        changes["plan"] = resolved.plan
    if not changes:
        return user
    updated = await users_repo.update(session, user, **changes)
    logger.info("Updated plan from RevenueCat user=%s plan=%s", user.id, resolved.plan)
    return updated


async def save_plan_period(session: AsyncSession, user_id: UUID, period: PlanPeriod) -> bool:
    """Save an unchanged plan's new period (a renewal, a trial that converted) when the
    row does not hold it; True when it changed. The reconcile's catch-up for a lost
    webhook: without it a paying user kept a trial's allowance."""
    user = await users_repo.get_by_id(session, user_id)
    if user is None:
        return False
    changes = _period_changes(user, period)
    if not changes:
        return False
    await users_repo.update(session, user, **changes)
    return True


async def apply_plan_for_app_user_id(
    session: AsyncSession,
    app_user_id: str,
    *,
    plan: str,
    period: PlanPeriod | None = None,
) -> bool:
    """Write *plan* (and *period*, when known; a free plan has none) to the account.
    True only when the plan itself changed: a new period alone (a renewal, a trial that
    converted) is saved but sends no receipt. Nothing to change publishes the row again
    (a webhook replay may follow a lost publish)."""
    if plan not in PLANS:
        raise ValueError(f"Unknown plan {plan!r}")
    try:
        user_id = UUID(app_user_id)
    except ValueError:
        logger.warning("RevenueCat webhook ignored invalid app_user_id=%s", log_safe(app_user_id))
        return False
    user = await users_repo.get_by_id(session, user_id)
    if user is None:
        logger.warning("RevenueCat webhook user not found id=%s", log_safe(app_user_id))
        return False
    if period is None and plan not in PAID_PLANS:
        period = FREE_PERIOD
    changes = _period_changes(user, period) if period is not None else {}
    if user.plan == plan:
        # No plan change — return False so the caller doesn't fire a duplicate
        # receipt email on every RENEWAL/replay of an already-Pro user. A replay
        # may follow a change whose publish failed: publish it (core/user_cache).
        if changes:
            await users_repo.update(session, user, **changes)
        else:
            await user_cache.publish_change(user.id)
        return False
    await users_repo.update(session, user, plan=plan, **changes)
    logger.info("RevenueCat webhook set plan=%s user=%s", plan, user_id)
    return True


async def handle_revenuecat_transfer(
    session: AsyncSession,
    settings: Settings,
    *,
    new_app_user_id: str,
    transferred_from: list[str],
) -> bool:
    """Move entitlements between app user ids.

    Fetches the target's plan from the RevenueCat API *before* any writes, then
    upgrades the target and only then re-reads each source. Returns False when
    the target plan could not be resolved so the webhook is not deduped and
    RevenueCat can retry. Never defaults the target to a paid plan.
    """
    cleaned_new = new_app_user_id.strip()
    if not cleaned_new:
        return False
    try:
        user_id = UUID(cleaned_new)
    except ValueError:
        logger.warning("RevenueCat TRANSFER ignored invalid app_user_id=%s", log_safe(cleaned_new))
        return False

    # End the caller's read (the stale check, a previous target's write) before the
    # RevenueCat call: an open transaction held a pooled connection across it.
    await session.commit()
    resolved = await resolve_plan_from_revenuecat(settings, cleaned_new)
    if resolved is None:
        logger.warning(
            "RevenueCat TRANSFER deferred; subscriber fetch failed app_user_id=%s",
            log_safe(cleaned_new),
        )
        return False

    user = await users_repo.get_by_id(session, user_id)
    if user is None:
        logger.warning("RevenueCat TRANSFER user not found id=%s", log_safe(cleaned_new))
        return False
    if user.plan != resolved.plan:
        await apply_plan_for_app_user_id(
            session, cleaned_new, plan=resolved.plan, period=resolved.period
        )
        logger.info("RevenueCat TRANSFER set plan=%s user=%s", resolved.plan, user_id)

    for old_id in transferred_from:
        cleaned = old_id.strip()
        if cleaned:
            await _resync_transfer_source(session, settings, cleaned)
    return True


async def _resync_transfer_source(
    session: AsyncSession, settings: Settings, app_user_id: str
) -> None:
    """The plan a source keeps after its entitlement moved: any other grant it holds.

    A source can still hold another product, store or promotional grant, and
    the hourly reconcile only re-checks paid rows, so setting it to free
    would stick until the app reopened. Unreadable falls back to free, as
    before: the moved entitlement is no longer this account's.
    """
    # The previous write re-read its row; end that transaction before the RevenueCat call.
    await session.commit()
    resolved = await resolve_plan_from_revenuecat(settings, app_user_id)
    if resolved is None:
        logger.warning(
            "RevenueCat TRANSFER source unreadable; free app_user_id=%s", log_safe(app_user_id)
        )
        resolved = SubscriberPlan(plan="free", period=FREE_PERIOD)
    await apply_plan_for_app_user_id(
        session, app_user_id, plan=resolved.plan, period=resolved.period
    )
