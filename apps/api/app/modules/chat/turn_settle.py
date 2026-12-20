"""Settle a finished turn in the database: its reply row, today's usage and quota.

``finalize_stream_turn_db`` saves the assistant reply (swapping out the one a
regenerate replaces), adds the turn's weighted tokens to the day's aggregate and
settles the turn's reservation to its actual usage. ``seed_usage_from_db`` reads
that aggregate back when Redis lost today's counter.
The jobs that follow a saved turn are ``post_turn``.
"""

import asyncio
import logging
import math
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import pool_liveness, turn_spend
from app.core.config import Settings
from app.gateways import stream_usage
from app.models import model_catalog
from app.modules.chat.context_window import estimate_tokens
from app.modules.chat.finalize.finalize_registry import clear_pending_finalize
from app.modules.chat.turn_deps import ChatTurnDeps
from app.modules.chat.turn_outcome import TurnOutcome, TurnUsage
from app.modules.chat.turn_prep import StreamContext
from app.modules.chat.turn_resources import refund_turn_quota
from app.repositories import usage as usage_repo
from app.services import quota as quota_service
from app.services.quota import utc_today

logger = logging.getLogger(__name__)


def turn_day(ctx: StreamContext) -> date:
    """The UTC day the turn's tokens were reserved on (today when it reserved none):
    every write of its usage goes there, its ``usage_daily`` row and its Redis settle
    alike, so a turn that crosses midnight is charged to one day, which a reseed reads."""
    return ctx.token_day or utc_today()


async def seed_usage_from_db(redis: Redis, session: AsyncSession, user_id: UUID) -> None:
    """Re-seed the Redis daily usage counter from the DB total.

    Also heals Redis/DB drift when a previous ``adjust_usage`` failed after
    commit (Redis flag). If Redis holds a stale value lower than the DB total,
    raise Redis to max(redis, db_total). Warm Redis with no heal flag skips
    Neon — do not pay get_total_for_date on every send.

    M9: errors are logged at warning (not debug) — a failed seed after Redis
    eviction means the turn proceeds with Redis at 0 despite prior usage in
    the DB, allowing the user to exceed daily limits. The caller may still
    proceed (best-effort), but this should be visible in logs.
    """
    try:
        # Hot path: Redis already has today's counter. Skip Neon so every turn
        # does not pay get_total_for_date. Missing key (eviction / new day)
        # still seeds from DB. Drift heal only runs when adjust_usage failed
        # after a commit and left a flag — not on every send.
        if await quota_service.has_daily_usage_key(redis, str(user_id)):
            if not await quota_service.usage_needs_heal(redis, str(user_id)):
                return
            db_total = await usage_repo.get_total_for_date(session, user_id, utc_today())
            await quota_service.heal_usage_drift(redis, str(user_id), db_total)
            await quota_service.clear_usage_needs_heal(redis, str(user_id))
            return
        db_total = await usage_repo.get_total_for_date(session, user_id, utc_today())
        await quota_service.seed_usage_if_missing(redis, str(user_id), db_total)
    except Exception:
        logger.warning(
            "Usage DB-seed failed user_id=%s — quota enforcement may start "
            "from 0 if Redis was evicted",
            user_id,
            exc_info=True,
        )


@dataclass(frozen=True)
class _TurnCharge:
    """What one turn costs, in the units each record keeps."""

    # Raw tokens: the message row shows these; they price the turn only where no cost was
    # reported (``est_cost``), and always price ``catalog_cost``.
    input_tokens: int
    output_tokens: int
    multiplier: float
    # The daily usage aggregate stores WEIGHTED tokens (the units Redis counts),
    # not raw: otherwise ``seed_usage_from_db`` re-seeds Redis with a raw total
    # after an eviction and the user silently gets ``multiplier``x more quota for
    # the rest of the day.
    weighted_input: int
    weighted_output: int
    weighted_total: int
    # Dollars the turn's calls were charged (``stream_usage.COST``: what OpenRouter
    # reported, a catalog estimate for a call that reported none); for a turn whose usage
    # holds no cost, RAW tokens x catalog prices (not quota-weighted), None when the
    # catalog has no price for the model.
    est_cost: float | None
    # The catalog's price for the same calls, each at its own model's rate
    # (``stream_usage.CATALOG``; the reply model's for a turn whose usage holds none),
    # logged beside the charge so a catalog price that drifted from what the endpoints
    # charge shows (``context_cache_eval logs``, on turns with no cache reads or writes,
    # which the charge prices and this does not).
    catalog_cost: float | None = None
    # What the turn spent before its reply saved: its reply's calls, the read and side
    # readers beside them, and the other paid calls it waited for (a search, OCR:
    # ``core/turn_spend``); none of the readers' tokens count on the user's quota. What
    # ``usage_daily.est_cost_usd`` adds.
    turn_cost: float = 0.0
    # Of input_tokens: read from the provider's prompt cache, and written to it.
    # Logged so production can see cache hits. The token quota ignores them; a reported
    # cost (``est_cost``) already prices them.
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    # The side calls' cache tokens (a tool selection, a lesson card): another model's, so
    # not the reply's above, and not read for its price drift (``reply_*`` below are).
    side_cache_tokens: int = 0
    # Of input_tokens: the side calls' (another model's), so the reply's own input, and the
    # share of it read from the cache, can be read apart.
    side_input_tokens: int = 0
    # The prompt's tokens as ``estimate_tokens`` counts them, logged beside the provider's
    # count so the estimate the history budget trusts can be checked (``context_cache_eval``).
    est_prompt_tokens: int = 0
    # The reply's own calls alone (the side calls' share taken out): one model's charge and
    # catalog price, and how many of its calls were priced from the catalog, so the drift
    # ``context_cache_eval logs`` reads is the reply model's, never a blend with a side
    # call's (a claim check on another model beside a free-chat reply).
    reply_cost: float | None = None
    reply_catalog_cost: float | None = None
    reply_estimated_calls: int = 0
    # Of the turn's calls, those priced from the catalog (no reported cost); 1 for a turn
    # whose usage holds no cost and some tokens, 0 for one with none (an instant reply).
    # ``context_cache_eval logs`` reads drift from ``reply_estimated_calls`` instead.
    estimated_calls: int = 0


def _turn_charge(ctx: StreamContext, assistant_text: str, usage: dict[str, int]) -> _TurnCharge:
    """The provider's reported usage, or an estimate where it reported none."""
    usage_input = usage.get("input")
    # A tool call's message has no content (None): it counts as empty, never as a crash.
    est_prompt_tokens = sum(estimate_tokens(m.get("content") or "") for m in ctx.prompt_messages)
    input_tokens = usage_input if usage_input is not None else est_prompt_tokens
    usage_output = usage.get("output")
    output_tokens = usage_output if usage_output is not None else estimate_tokens(assistant_text)
    multiplier = model_catalog.quota_multiplier(ctx.model)
    reply_catalog = model_catalog.estimate_cost_usd(
        ctx.model, input_tokens=input_tokens, output_tokens=output_tokens
    )
    catalog_cost = (
        stream_usage.usd(usage[stream_usage.CATALOG])
        if stream_usage.CATALOG in usage
        else reply_catalog
    )
    est_cost = (
        stream_usage.usd(usage[stream_usage.COST]) if stream_usage.COST in usage else reply_catalog
    )
    estimated_calls = (
        usage.get(stream_usage.ESTIMATED, 0)
        if stream_usage.COST in usage
        else int(input_tokens + output_tokens > 0)
    )
    return _TurnCharge(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        multiplier=multiplier,
        weighted_input=math.ceil(input_tokens * multiplier),
        weighted_output=math.ceil(output_tokens * multiplier),
        weighted_total=math.ceil((input_tokens + output_tokens) * multiplier),
        est_cost=est_cost,
        catalog_cost=catalog_cost,
        # The reply's calls are in the turn's spend too: whichever is larger, so a reply
        # priced here (no call metered, as in a mock turn) is never left out.
        turn_cost=max(est_cost or 0.0, turn_spend.turn_spend_usd() or 0.0),
        cached_input_tokens=usage.get("cached_input", 0),
        cache_write_tokens=usage.get("cache_write", 0),
        side_cache_tokens=usage.get(stream_usage.SIDE_CACHE, 0),
        side_input_tokens=usage.get(stream_usage.SIDE_INPUT, 0),
        est_prompt_tokens=est_prompt_tokens,
        estimated_calls=estimated_calls,
        reply_cost=None
        if est_cost is None
        else max(0.0, est_cost - stream_usage.usd(usage.get(stream_usage.SIDE_COST, 0))),
        reply_catalog_cost=None
        if catalog_cost is None
        else max(0.0, catalog_cost - stream_usage.usd(usage.get(stream_usage.SIDE_CATALOG, 0))),
        reply_estimated_calls=max(0, estimated_calls - usage.get(stream_usage.SIDE_ESTIMATED, 0)),
    )


def _log_turn_cost(ctx: StreamContext, charge: _TurnCharge) -> None:
    def dollars(value: float | None) -> str:
        return f"{value:.6f}" if value is not None else "unknown"

    logger.info(
        "turn_cost user_id=%s model=%s input_tokens=%s output_tokens=%s "
        "cached_input_tokens=%s cache_write_tokens=%s side_cache_tokens=%s side_input_tokens=%s "
        "est_prompt_tokens=%s cost_usd=%s "
        "catalog_cost_usd=%s cost_estimated_calls=%s reply_cost_usd=%s "
        "reply_catalog_cost_usd=%s reply_estimated_calls=%s turn_cost_usd=%s quota_multiplier=%s",
        ctx.user_id,
        ctx.model,
        charge.input_tokens,
        charge.output_tokens,
        charge.cached_input_tokens,
        charge.cache_write_tokens,
        charge.side_cache_tokens,
        charge.side_input_tokens,
        charge.est_prompt_tokens,
        dollars(charge.est_cost),
        dollars(charge.catalog_cost),
        charge.estimated_calls,
        dollars(charge.reply_cost),
        dollars(charge.reply_catalog_cost),
        charge.reply_estimated_calls,
        dollars(charge.turn_cost),
        charge.multiplier,
    )


async def _write_reply_rows(
    deps: ChatTurnDeps,
    session: AsyncSession,
    ctx: StreamContext,
    assistant_text: str,
    charge: _TurnCharge,
    outcome: TurnOutcome | None,
) -> list[str]:
    """The reply, its photo links, the chat's touch and the day's usage, uncommitted.

    Returns the storage keys of a replaced reply's attachments: their bytes are
    deleted only after the commit.
    """
    pending_storage_keys: list[str] = []
    replaced_client_id = None
    # Replace the prior assistant atomically with the new reply so a
    # crash cannot leave zero assistant messages after regenerate.
    if ctx.regenerate_backup is not None:
        old = await deps.messages.get_by_id(session, ctx.regenerate_backup.message_id, ctx.chat_id)
        if old is not None:
            # Detach rows in this transaction; delete bytes only after
            # commit so a failed finalize cannot orphan storage keys
            # that still have DB rows (or vice versa).
            pending_storage_keys = await deps.attachments.detach_attachments_for_messages(
                session, [old.id], commit=False
            )
            replaced_client_id = getattr(old, "client_message_id", None)
            await session.delete(old)

    assistant_message = await deps.messages.create(
        session,
        chat_id=ctx.chat_id,
        user_id=ctx.user_id,
        role="assistant",
        content=assistant_text,
        model=ctx.model,
        input_tokens=charge.input_tokens,
        output_tokens=charge.output_tokens,
        message_id=ctx.assistant_message_id,
        # A stopped or cut-off reply says so after a reload too.
        completion=outcome.completion if outcome is not None else None,
        commit=False,  # batch with touch + usage into one commit
    )
    if replaced_client_id is not None:
        # create(commit=False) has flushed the deletion. The unique ID is free now.
        assistant_message.client_message_id = replaced_client_id
    if ctx.answer_photo_ids:
        # The reply's photo was stored while it streamed; it belongs to this row.
        await deps.attachment_links.link_to_message(
            session,
            user_id=ctx.user_id,
            attachment_ids=ctx.answer_photo_ids,
            message_id=assistant_message.id,
            commit=False,
        )
    if outcome is not None:
        # stream_and_finalize preassigns these; direct callers also
        # receive the flushed row's identity before commit returns.
        if outcome.message_id is None:
            outcome.message_id = str(assistant_message.id)
        if outcome.resolved_model is None:
            outcome.resolved_model = ctx.model
        outcome.recalled = outcome.recalled or ctx.recalled_count
        outcome.memory_hints = outcome.memory_hints or list(ctx.memory_hints)
        outcome.context_summarized = outcome.context_summarized or ctx.context_summarized

    await deps.chats.touch_by_id(session, ctx.chat_id, commit=False)

    # Usage write is NOT swallowed: if the daily aggregate misses this
    # turn, a later Redis eviction re-seeds from the DB total and the
    # user gets free quota. Let the exception propagate so the caller
    # refunds the reservation and the commit never runs (the message
    # insert rolls back with the usage row).
    await deps.usage.add_tokens(
        session,
        ctx.user_id,
        turn_day(ctx),
        # Weighted so the daily aggregate matches Redis units and
        # re-seeds correctly after an eviction (see _TurnCharge).
        input_tokens=charge.weighted_input,
        output_tokens=charge.weighted_output,
        # Every call of the turn: reported costs, else raw tokens x catalog prices.
        est_cost_usd=charge.turn_cost,
        commit=False,
    )
    return pending_storage_keys


async def _settle_quota(
    deps: ChatTurnDeps, redis: Redis, ctx: StreamContext, settings: Settings, charge: _TurnCharge
) -> TurnUsage | None:
    """Settle the reservation to the turn's weighted usage, after the reply committed.

    Returns the day's usage after it, which ``done`` carries: the phone read it with a
    GET after every turn (code-health audit NET-14). None when the settle failed.

    The overshoot is capped at the user's daily limit so one turn's actual >
    reserved delta can't push the counter past the cap (which would make later
    reserve_usage_up_to calls under-report remaining quota). A failure here must not
    refund the whole reservation: the reply already persisted.
    """
    daily_limit = (
        deps.quota.daily_limit_for_user(ctx.user, settings) if ctx.user is not None else None
    )
    used = None
    try:
        # H2: retry adjust_usage with short backoff so a transient Redis
        # blip doesn't leave the reservation inflated (user loses quota
        # on subsequent turns). On persistent failure, the next turn's
        # heal_usage_drift will correct the drift from the DB total.
        for _attempt in range(3):
            try:
                used = await deps.quota.adjust_usage(
                    redis,
                    str(ctx.user_id),
                    ctx.reserved_tokens,
                    charge.weighted_total,
                    daily_limit=daily_limit,
                    day=turn_day(ctx),
                )
                break
            except Exception:
                if _attempt == 2:
                    raise
                await asyncio.sleep(0.1 * (_attempt + 1))
    except Exception:
        logger.warning(
            "adjust_usage failed after finalize commit; Redis may drift "
            "from the DB total — heal_usage_drift on next turn will correct",
            exc_info=True,
        )
        try:
            await deps.quota.mark_usage_needs_heal(redis, str(ctx.user_id), day=turn_day(ctx))
        except Exception:
            logger.warning(
                "mark_usage_needs_heal failed after adjust_usage; heal may not run",
                exc_info=True,
            )
    # Global spend is not added here: the gateway metered every call of the turn as it ran,
    # at the cost OpenRouter reported, else its own model's catalog price (``gateways/llm_spend``).
    if used is None or daily_limit is None or ctx.user is None:
        return None
    try:
        messages = await deps.quota.messages_used(redis, ctx.user_id)
    except Exception:
        logger.warning("Reading the day's messages failed after a turn", exc_info=True)
        messages = None
    return TurnUsage(
        used_tokens=used,
        daily_limit=daily_limit,
        messages_used=messages,
        daily_messages=deps.quota.daily_message_limit(ctx.user, settings),
    )


async def finalize_stream_turn_db(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    assistant_text: str,
    usage: dict[str, int],
    outcome: TurnOutcome | None,
) -> None:
    """Save the reply and the day's usage in one commit, then settle the reservation.

    A failed write refunds the whole reservation and raises; the finalize marker
    is cleared either way.
    """
    charge = _turn_charge(ctx, assistant_text, usage)
    _log_turn_cost(ctx, charge)
    pending_storage_keys: list[str] = []
    committed = False

    async def save(session: AsyncSession) -> None:
        nonlocal pending_storage_keys, committed
        pending_storage_keys = await _write_reply_rows(
            deps, session, ctx, assistant_text, charge, outcome
        )
        # The create flush already supplies the row identity. No refresh
        # is needed after commit: a failed read must not report a saved
        # reply as failed or refund its charged quota.
        await session.commit()
        committed = True

    try:
        # Saved on a new connection when the first statement finds the pooled one dead.
        await pool_liveness.run_unit(deps.session_factory, save)
        day_usage = await _settle_quota(deps, redis, ctx, settings, charge)
        if outcome is not None:
            outcome.usage = day_usage
    except Exception:
        logger.exception("Stream-turn finalize failed; refunding reserved quota")
        try:
            await refund_turn_quota(
                deps,
                redis,
                ctx.user_id,
                ctx.reserved_tokens,
                ctx.message_day,
                token_day=ctx.token_day,
            )
        except Exception:
            logger.exception("Turn quota refund failed after finalize error")
        raise
    finally:
        await clear_pending_finalize(redis, ctx.chat_id)
        if committed and pending_storage_keys:
            # The replaced reply's rows are gone: a failed delete only the queue retries.
            failed = await deps.attachments.delete_storage_keys(settings, pending_storage_keys)
            await deps.attachments.enqueue_failed_storage_deletes(failed)


async def charge_unsent_reply(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    *,
    sent_text: str,
    usage: dict[str, int],
) -> TurnUsage | None:
    """Charge a reply the server sent but saves none of (its client says it drew none).

    A client's count can only shorten the reply that saves, never what the turn costs: the
    text went out, so its message stays taken and its tokens settle to what it used, in the
    day's row too (a reseed keeps them). A failed row write still settles Redis. Returns
    the day's usage after it (None when the settle failed).
    """
    charge = _turn_charge(ctx, sent_text, usage)
    _log_turn_cost(ctx, charge)

    async def record(session: AsyncSession) -> None:
        await deps.usage.add_tokens(
            session,
            ctx.user_id,
            turn_day(ctx),
            input_tokens=charge.weighted_input,
            output_tokens=charge.weighted_output,
            est_cost_usd=charge.turn_cost,
            commit=False,
        )
        await session.commit()

    try:
        await pool_liveness.run_unit(deps.session_factory, record)
    except Exception:
        logger.exception("Usage row for an unsaved reply failed user_id=%s", ctx.user_id)
    # The day's counts after it, which ``done`` carries, as after a saved reply.
    return await _settle_quota(deps, redis, ctx, settings, charge)
