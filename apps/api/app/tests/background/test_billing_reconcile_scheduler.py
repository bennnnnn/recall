from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest

from app.background import billing_reconcile_scheduler
from app.core.config import Settings
from app.modules.billing.subscription import FREE_PERIOD, SubscriberPlan
from app.tests.fakes import FakeSessionCM


def _rows(by_plan: dict[str, list[UUID]]):
    """list_ids_by_plan over an in-memory table: one page per plan, then empty."""

    async def list_ids_by_plan(_session, *, plan, after_id=None, limit=25):
        ids = by_plan.get(plan, [])
        return [] if after_id is not None else ids[:limit]

    return AsyncMock(side_effect=list_ids_by_plan)


async def _run(by_plan: dict[str, list[UUID]], resolved: dict[str, str | None]):
    session = AsyncMock()
    lock: Any = SimpleNamespace(refresh=AsyncMock(return_value=True))
    settings = Settings(
        revenuecat_secret_key="sk_test",
        billing_reconcile_batch_size=25,
        billing_reconcile_rest_gap_seconds=0,
    )

    async def resolve(_settings, app_user_id):
        plan = resolved[app_user_id]
        return None if plan is None else SubscriberPlan(plan, FREE_PERIOD)

    with (
        patch(
            "app.background.billing_reconcile_scheduler.SessionLocal",
            return_value=FakeSessionCM(session),
        ),
        patch(
            "app.background.billing_reconcile_scheduler.users_repo.list_ids_by_plan",
            _rows(by_plan),
        ),
        patch(
            "app.background.billing_reconcile_scheduler.subscription_service.resolve_plan_from_revenuecat",
            AsyncMock(side_effect=resolve),
        ) as resolve_mock,
        patch(
            "app.background.billing_reconcile_scheduler.subscription_service.apply_plan_for_app_user_id",
            AsyncMock(return_value=True),
        ) as apply,
        patch(
            "app.background.billing_reconcile_scheduler.subscription_service.save_plan_period",
            AsyncMock(return_value=False),
        ) as save_period,
    ):
        await billing_reconcile_scheduler._billing_cycle(settings, lock)
    return resolve_mock, apply, save_period


@pytest.mark.asyncio
async def test_billing_cycle_downgrades_pro_user_without_entitlement():
    pro_id = uuid4()
    resolve, apply, _save = await _run({"pro": [pro_id]}, {str(pro_id): "free"})

    resolve.assert_awaited_once()
    apply.assert_awaited_once()
    assert apply.await_args.args[1] == str(pro_id)
    assert apply.await_args.kwargs["plan"] == "free"


@pytest.mark.asyncio
async def test_billing_cycle_leaves_matching_plans_alone_but_saves_their_period():
    # A lost RENEWAL webhook: the plan holds, its new period (a trial converted) is saved.
    pro_id = uuid4()
    _resolve, apply, save_period = await _run({"pro": [pro_id]}, {str(pro_id): "pro"})
    apply.assert_not_awaited()
    save_period.assert_awaited_once()
    assert save_period.await_args.args[1:] == (pro_id, FREE_PERIOD)


@pytest.mark.asyncio
async def test_billing_cycle_keeps_pro_when_subscriber_fetch_fails():
    pro_id = uuid4()
    _resolve, apply, save_period = await _run({"pro": [pro_id]}, {str(pro_id): None})
    apply.assert_not_awaited()
    save_period.assert_not_awaited()


def test_billing_scheduler_disabled_without_secret():
    settings = Settings(billing_reconcile_enabled=True, revenuecat_secret_key="")
    assert billing_reconcile_scheduler._scheduler_enabled(settings) is False
    settings = Settings(billing_reconcile_enabled=True, revenuecat_secret_key="sk")
    assert billing_reconcile_scheduler._scheduler_enabled(settings) is True
