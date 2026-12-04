from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.gateways import revenuecat_gateway
from app.modules.billing import subscription as subscription_service
from app.modules.billing.subscription import FREE_PERIOD, SubscriberPlan
from app.tests.fakes import fake_session, make_user


def test_entitlement_active_lifetime():
    payload = {
        "subscriber": {
            "entitlements": {
                "recall_pro": {"expires_date": None},
            }
        }
    }
    assert revenuecat_gateway.entitlement_active(payload, "recall_pro") is True


def test_entitlement_active_future_expiry():
    future = (datetime.now(UTC) + timedelta(days=7)).isoformat().replace("+00:00", "Z")
    payload = {"subscriber": {"entitlements": {"recall_pro": {"expires_date": future}}}}
    assert revenuecat_gateway.entitlement_active(payload, "recall_pro") is True


def test_entitlement_active_expired():
    past = (datetime.now(UTC) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    payload = {"subscriber": {"entitlements": {"recall_pro": {"expires_date": past}}}}
    assert revenuecat_gateway.entitlement_active(payload, "recall_pro") is False


def _rc_time(delta: timedelta) -> str:
    return (datetime.now(UTC) + delta).isoformat().replace("+00:00", "Z")


@pytest.mark.parametrize(
    "expires, grace, active",
    [
        (timedelta(days=-1), timedelta(days=6), True),  # BILLING_ISSUE: store grace period
        (timedelta(days=-1), timedelta(minutes=-5), False),  # grace over too
        (timedelta(days=-1), None, False),
        (timedelta(days=-1), "", False),
        (timedelta(days=-1), "not-a-date", False),
        (timedelta(days=3), timedelta(days=-10), True),  # an old grace never cuts access
        ("not-a-date", timedelta(days=2), True),
    ],
)
def test_entitlement_active_honors_the_grace_period(expires, grace, active) -> None:
    def _field(value):
        return _rc_time(value) if isinstance(value, timedelta) else value

    ent = {"expires_date": _field(expires), "grace_period_expires_date": _field(grace)}
    payload = {"subscriber": {"entitlements": {"recall_pro": ent}}}
    assert revenuecat_gateway.entitlement_active(payload, "recall_pro") is active


@pytest.mark.asyncio
async def test_reconcile_keeps_a_grace_period_subscriber_paid():
    """The hourly reconcile and app-open sync read the same entitlement rule."""
    ent = {
        "expires_date": _rc_time(timedelta(hours=-2)),
        "grace_period_expires_date": _rc_time(timedelta(days=5)),
    }
    payload = {"subscriber": {"entitlements": {"recall_pro": ent}}}
    with patch.object(
        subscription_service.revenuecat_gateway,
        "fetch_subscriber",
        AsyncMock(return_value=payload),
    ):
        resolved = await subscription_service.resolve_plan_from_revenuecat(
            Settings(revenuecat_secret_key="sk_test"), str(uuid4())
        )
    assert resolved is not None and resolved.plan == "pro"


@pytest.mark.asyncio
async def test_sync_user_plan_from_revenuecat_upgrades():
    user = MagicMock()
    user.id = uuid4()
    user.plan = "free"
    session = AsyncMock()
    settings = Settings(revenuecat_secret_key="sk_test", revenuecat_entitlement_id="recall_pro")
    payload = {"subscriber": {"entitlements": {"recall_pro": {"expires_date": None}}}}

    with patch(
        "app.modules.billing.subscription.revenuecat_gateway.fetch_subscriber",
        AsyncMock(return_value=payload),
    ):
        with patch(
            "app.modules.billing.subscription.users_repo.update",
            AsyncMock(return_value=MagicMock(plan="pro")),
        ) as update:
            updated = await subscription_service.sync_user_plan_from_revenuecat(
                session, user, settings
            )
    assert updated.plan == "pro"
    update.assert_awaited_once()


@pytest.mark.asyncio
async def test_sync_user_plan_when_the_store_does_not_answer_is_a_503():
    """No answer is not "still free": the phone then says the plan will update shortly."""
    user = make_user(plan="free")
    settings = Settings(revenuecat_secret_key="sk_test")
    with (
        patch(
            "app.modules.billing.subscription.revenuecat_gateway.fetch_subscriber",
            AsyncMock(return_value=None),
        ),
        pytest.raises(subscription_service.StoreUnreachableError) as caught,
    ):
        await subscription_service.sync_user_plan_from_revenuecat(AsyncMock(), user, settings)
    assert (caught.value.status_code, caught.value.code) == (503, "store_unreachable")


@pytest.mark.asyncio
async def test_apply_plan_for_app_user_id():
    user_id = uuid4()
    user = MagicMock()
    user.plan = "free"
    session = AsyncMock()

    with patch(
        "app.modules.billing.subscription.users_repo.get_by_id",
        AsyncMock(return_value=user),
    ):
        with patch(
            "app.modules.billing.subscription.users_repo.update",
            AsyncMock(return_value=MagicMock(plan="pro")),
        ) as update:
            ok = await subscription_service.apply_plan_for_app_user_id(
                session,
                str(user_id),
                plan="pro",
            )
    assert ok is True
    update.assert_awaited_once()


@pytest.mark.asyncio
async def test_apply_plan_replay_publishes_the_unchanged_plan():
    """A redelivery after a change whose publish failed (503) must reach every machine's
    cached copy: the plan is already saved, so the no-change path publishes."""
    user = MagicMock(id=uuid4(), plan="pro")

    with (
        patch(
            "app.modules.billing.subscription.users_repo.get_by_id",
            AsyncMock(return_value=user),
        ),
        patch("app.modules.billing.subscription.users_repo.update", AsyncMock()) as update,
        patch("app.modules.billing.subscription.user_cache.publish_change", AsyncMock()) as publish,
    ):
        applied = await subscription_service.apply_plan_for_app_user_id(
            AsyncMock(), str(user.id), plan="pro"
        )

    assert applied is False
    update.assert_not_awaited()
    publish.assert_awaited_once_with(user.id)


@pytest.mark.asyncio
async def test_is_stale_rc_event_when_older_than_watermark():
    user_id = uuid4()
    user = MagicMock()
    user.rc_last_event_at_ms = 200
    session = AsyncMock()

    with patch(
        "app.modules.billing.subscription.users_repo.get_by_id",
        AsyncMock(return_value=user),
    ):
        assert await subscription_service.is_stale_rc_event(session, str(user_id), 100) is True
        assert await subscription_service.is_stale_rc_event(session, str(user_id), 200) is False
        assert await subscription_service.is_stale_rc_event(session, str(user_id), 250) is False


@pytest.mark.asyncio
async def test_is_stale_rc_event_false_when_no_watermark():
    user_id = uuid4()
    user = MagicMock()
    user.rc_last_event_at_ms = None
    session = AsyncMock()

    with patch(
        "app.modules.billing.subscription.users_repo.get_by_id",
        AsyncMock(return_value=user),
    ):
        assert await subscription_service.is_stale_rc_event(session, str(user_id), 100) is False


@pytest.mark.asyncio
async def test_advance_rc_event_watermark_moves_forward_only():
    user_id = uuid4()
    user = MagicMock()
    user.rc_last_event_at_ms = 200
    session = AsyncMock()

    with patch(
        "app.modules.billing.subscription.users_repo.get_by_id",
        AsyncMock(return_value=user),
    ):
        with patch(
            "app.modules.billing.subscription.users_repo.update",
            AsyncMock(return_value=user),
        ) as update:
            await subscription_service.advance_rc_event_watermark(session, str(user_id), 150)
            update.assert_not_awaited()

            await subscription_service.advance_rc_event_watermark(session, str(user_id), 200)
            update.assert_not_awaited()

            await subscription_service.advance_rc_event_watermark(session, str(user_id), 250)
            update.assert_awaited_once_with(session, user, rc_last_event_at_ms=250)


@pytest.mark.asyncio
async def test_handle_revenuecat_transfer_downgrades_old_and_syncs_new():
    old_id = uuid4()
    new_id = uuid4()
    user = MagicMock()
    user.id = new_id
    user.plan = "free"
    session = AsyncMock()
    settings = Settings(revenuecat_secret_key="sk_test", revenuecat_entitlement_id="recall_pro")

    plans = {
        str(new_id): SubscriberPlan("pro", FREE_PERIOD),
        str(old_id): SubscriberPlan("free", FREE_PERIOD),
    }
    with (
        patch(
            "app.modules.billing.subscription.resolve_plan_from_revenuecat",
            AsyncMock(side_effect=lambda _settings, app_user_id: plans[app_user_id]),
        ) as resolve_mock,
        patch(
            "app.modules.billing.subscription.users_repo.get_by_id",
            AsyncMock(return_value=user),
        ),
        patch(
            "app.modules.billing.subscription.users_repo.update",
            AsyncMock(return_value=user),
        ) as update,
        patch(
            "app.modules.billing.subscription.apply_plan_for_app_user_id",
            AsyncMock(return_value=True),
        ) as apply_mock,
    ):
        ok = await subscription_service.handle_revenuecat_transfer(
            session,
            settings,
            new_app_user_id=str(new_id),
            transferred_from=[str(old_id), "  "],
        )

    assert ok is True
    update.assert_not_awaited()
    assert apply_mock.await_count == 2
    apply_mock.assert_any_await(session, str(new_id), plan="pro", period=FREE_PERIOD)
    apply_mock.assert_any_await(session, str(old_id), plan="free", period=FREE_PERIOD)
    # The target is read before any write; then each source is re-read.
    assert [call.args[1] for call in resolve_mock.await_args_list] == [str(new_id), str(old_id)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "source_reads, source_plan",
    [
        ("free", "free"),  # its only grant moved
        ("pro", "pro"),  # it still holds another product or a promotional grant
        (None, "free"),  # unreadable: the moved entitlement is no longer its own
    ],
)
async def test_handle_revenuecat_transfer_rereads_each_source(
    source_reads: str | None, source_plan: str
):
    old_id, new_id = str(uuid4()), str(uuid4())
    target = MagicMock()
    target.plan = "pro"
    plans = {
        new_id: SubscriberPlan("pro", FREE_PERIOD),
        old_id: None if source_reads is None else SubscriberPlan(source_reads, FREE_PERIOD),
    }
    with (
        patch(
            "app.modules.billing.subscription.resolve_plan_from_revenuecat",
            AsyncMock(side_effect=lambda _settings, app_user_id: plans[app_user_id]),
        ),
        patch(
            "app.modules.billing.subscription.users_repo.get_by_id",
            AsyncMock(return_value=target),
        ),
        patch(
            "app.modules.billing.subscription.apply_plan_for_app_user_id",
            AsyncMock(return_value=True),
        ) as apply_mock,
    ):
        ok = await subscription_service.handle_revenuecat_transfer(
            AsyncMock(),
            Settings(revenuecat_secret_key="sk_test"),
            new_app_user_id=new_id,
            transferred_from=[old_id],
        )

    assert ok is True
    apply_mock.assert_awaited_once()
    source_call = apply_mock.await_args
    assert source_call is not None
    assert source_call.args[1] == old_id
    assert source_call.kwargs["plan"] == source_plan


@pytest.mark.asyncio
async def test_handle_revenuecat_transfer_skips_invalid_new_id():
    session = AsyncMock()
    settings = Settings()

    with (
        patch(
            "app.modules.billing.subscription.apply_plan_for_app_user_id",
            AsyncMock(),
        ) as apply_mock,
        patch(
            "app.modules.billing.subscription.resolve_plan_from_revenuecat",
            AsyncMock(),
        ) as resolve_mock,
    ):
        ok = await subscription_service.handle_revenuecat_transfer(
            session,
            settings,
            new_app_user_id="not-a-uuid",
            transferred_from=["someone"],
        )

    assert ok is False
    apply_mock.assert_not_awaited()
    resolve_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_revenuecat_transfer_does_not_downgrade_when_fetch_fails():
    old_id = uuid4()
    new_id = uuid4()
    session = AsyncMock()
    settings = Settings(revenuecat_secret_key="sk_test")

    with (
        patch(
            "app.modules.billing.subscription.resolve_plan_from_revenuecat",
            AsyncMock(return_value=None),
        ),
        patch(
            "app.modules.billing.subscription.apply_plan_for_app_user_id",
            AsyncMock(),
        ) as apply_mock,
        patch(
            "app.modules.billing.subscription.users_repo.get_by_id",
            AsyncMock(),
        ) as get_mock,
    ):
        ok = await subscription_service.handle_revenuecat_transfer(
            session,
            settings,
            new_app_user_id=str(new_id),
            transferred_from=[str(old_id)],
        )

    assert ok is False
    apply_mock.assert_not_awaited()
    get_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_resolve_plan_from_revenuecat_none_without_secret():
    settings = Settings(revenuecat_secret_key="")
    with patch(
        "app.modules.billing.subscription.revenuecat_gateway.fetch_subscriber",
        AsyncMock(),
    ) as fetch:
        assert await subscription_service.resolve_plan_from_revenuecat(settings, "u") is None
    fetch.assert_not_awaited()


_USER_ID = "3f2b8c1e-9a4d-4e6f-8b7a-1c2d3e4f5a6b"
_ANONYMOUS_ID = "$RCAnonymousID:8b6fe9f9d5ad4b8f9b5fa4a8b8c7e6e5"


@pytest.mark.parametrize(
    "app_user_id, url_segment",
    [
        (_USER_ID, _USER_ID),
        (_USER_ID.upper(), _USER_ID.upper()),
        (_ANONYMOUS_ID, "%24RCAnonymousID%3A8b6fe9f9d5ad4b8f9b5fa4a8b8c7e6e5"),
    ],
)
@pytest.mark.asyncio
async def test_a_real_subscriber_id_is_asked_for(
    monkeypatch: pytest.MonkeyPatch, app_user_id: str, url_segment: str
) -> None:
    """Our user ids and RevenueCat's anonymous ids reach the subscriber URL as before."""
    asked: list[str] = []

    class _Client:
        async def get(self, url: str, **_: object) -> object:
            asked.append(url)
            return SimpleNamespace(status_code=404)

    monkeypatch.setattr(revenuecat_gateway, "get_pooled_client", lambda _timeout: _Client())
    assert revenuecat_gateway.subscriber_id(app_user_id) == app_user_id
    await revenuecat_gateway.fetch_subscriber("sk_test", app_user_id)
    assert asked == [f"{revenuecat_gateway.REVENUECAT_API}/{url_segment}"]


@pytest.mark.parametrize(
    "app_user_id",
    [
        "",
        ".",
        "..",
        "../../v2/projects?x=1",
        f"{_USER_ID}/attributes",
        f"{_USER_ID}?x=1",
        f"{_USER_ID}\n",
        f" {_USER_ID}",
        _USER_ID.replace("-", ""),
        _USER_ID[:-1],
        "%2e%2e",
        "user-1",
        "$RCAnonymousID:",
        _ANONYMOUS_ID[:-1],
        f"{_ANONYMOUS_ID}0",
        "$RCAnonymousID:../../v2/projects",
        "$rcanonymousid:8b6fe9f9d5ad4b8f9b5fa4a8b8c7e6e5",
    ],
)
@pytest.mark.asyncio
async def test_an_id_of_no_subscriber_shape_asks_nothing(
    monkeypatch: pytest.MonkeyPatch, app_user_id: str
) -> None:
    """CodeQL py/partial-ssrf: only a UUID or an anonymous id is put in the URL, so a "/",
    "?", "..", a line break or an encoded step in a webhook's id never reaches RevenueCat."""

    def no_client(_timeout: float) -> object:
        raise AssertionError("no request")

    monkeypatch.setattr(revenuecat_gateway, "get_pooled_client", no_client)
    assert revenuecat_gateway.subscriber_id(app_user_id) is None
    assert await revenuecat_gateway.fetch_subscriber("sk_test", app_user_id) is None


@pytest.mark.asyncio
async def test_a_transfer_ends_the_open_read_before_asking_revenuecat() -> None:
    """Each target was asked with the caller's read (or the last target's) still open."""
    steps: list[str] = []
    session = fake_session(commit=AsyncMock(side_effect=lambda: steps.append("commit")))

    async def resolve(_settings: Settings, _app_user_id: str) -> SubscriberPlan:
        steps.append("revenuecat")
        return SubscriberPlan("free", FREE_PERIOD)

    with (
        patch("app.modules.billing.subscription.resolve_plan_from_revenuecat", resolve),
        patch(
            "app.modules.billing.subscription.users_repo.get_by_id",
            AsyncMock(return_value=MagicMock(plan="free")),
        ),
    ):
        assert await subscription_service.handle_revenuecat_transfer(
            session, Settings(), new_app_user_id=str(uuid4()), transferred_from=[]
        )
    assert steps == ["commit", "revenuecat"]


def _bought(*, sandbox: bool, product: str = "recall_pro_monthly", key: str | None = None) -> dict:
    """A subscriber whose Pro comes from *product*, bought in the sandbox or not."""
    return {
        "subscriber": {
            "entitlements": {
                "recall_pro": {
                    "expires_date": _rc_time(timedelta(days=3)),
                    "product_identifier": product,
                }
            },
            "subscriptions": {key or product: {"is_sandbox": sandbox, "store": "app_store"}},
        }
    }


@pytest.mark.parametrize(
    "payload, counts",
    [
        (_bought(sandbox=False), True),
        (_bought(sandbox=True), False),
        # Play: the entitlement names the base plan; the record is keyed by the product.
        (_bought(sandbox=True, product="recall_pro:monthly", key="recall_pro"), False),
        (_bought(sandbox=False, product="recall_pro:monthly", key="recall_pro"), True),
    ],
)
def test_a_sandbox_purchase_counts_only_where_allowed(payload, counts) -> None:
    assert (
        revenuecat_gateway.entitlement_active(payload, "recall_pro", allow_sandbox=False) is counts
    )
    assert revenuecat_gateway.entitlement_active(payload, "recall_pro") is True


def test_a_promotional_grant_is_no_test_purchase() -> None:
    payload = {
        "subscriber": {
            "entitlements": {
                "recall_pro": {"expires_date": None, "product_identifier": "rc_promo_pro_lifetime"}
            },
            "subscriptions": {
                "rc_promo_pro_lifetime": {"is_sandbox": False, "store": "promotional"}
            },
        }
    }
    assert revenuecat_gateway.entitlement_active(payload, "recall_pro", allow_sandbox=False) is True


@pytest.mark.parametrize(
    "environment, allowed, user, counts",
    [
        ("production", [], "u-1", False),
        ("production", ["u-1"], "u-1", True),
        ("production", ["u-2"], "u-1", False),
        # An App Review window: the reviewer's account is not known ahead.
        ("production", ["*"], "u-1", True),
        ("production", [""], "", False),
        ("development", [], "u-1", True),
    ],
)
def test_sandbox_purchases_count_for_allowed_accounts(environment, allowed, user, counts) -> None:
    settings = Settings(environment=environment, revenuecat_sandbox_allowed_user_ids=allowed)
    assert subscription_service.sandbox_purchases_count(settings, user) is counts


@pytest.mark.asyncio
async def test_a_testers_free_purchase_never_makes_a_production_account_pro() -> None:
    """The phone's sync and the hourly reconcile read the same rule as the webhook."""
    user_id = str(uuid4())
    with patch(
        "app.modules.billing.subscription.revenuecat_gateway.fetch_subscriber",
        AsyncMock(return_value=_bought(sandbox=True)),
    ):
        production = Settings(revenuecat_secret_key="sk", environment="production")
        resolved = await subscription_service.resolve_plan_from_revenuecat(production, user_id)
        assert resolved is not None and resolved.plan == "free"
        reviewer = Settings(
            revenuecat_secret_key="sk",
            environment="production",
            revenuecat_sandbox_allowed_user_ids=[user_id],
        )
        resolved = await subscription_service.resolve_plan_from_revenuecat(reviewer, user_id)
        assert resolved is not None and resolved.plan == "pro"
