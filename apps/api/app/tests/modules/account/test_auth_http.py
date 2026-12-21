import pytest

"""/auth over HTTP: the signed-in profile, its settings, and dev login."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.models.schemas import UserOut
from app.tests.api_support import api_user, app_with_user

# ── auth /me ───────────────────────────────────────────────────────────────────


def test_me_returns_user():
    user = api_user()
    client = TestClient(app_with_user(user))
    r = client.get("/auth/me", headers={"Authorization": "Bearer tok"})
    assert r.status_code == 200
    assert r.json()["email"] == user.email


def test_me_patch_updates_user():
    user = api_user()
    app = app_with_user(user)

    with patch(
        "app.modules.account.lifecycle.users_repo.update",
        AsyncMock(return_value=user),
    ):
        client = TestClient(app)
        r = client.patch(
            "/auth/me",
            headers={"Authorization": "Bearer tok"},
            json={"response_tone": "professional"},
        )
    assert r.status_code == 200


@pytest.mark.parametrize("level", ["off", "some", "more"])
def test_me_patch_sets_how_many_emoji_replies_use(level: str):
    user = api_user()
    update = AsyncMock(return_value=user)

    with patch("app.modules.account.lifecycle.users_repo.update", update):
        r = TestClient(app_with_user(user)).patch(
            "/auth/me", headers={"Authorization": "Bearer tok"}, json={"emoji_use": level}
        )
    assert r.status_code == 200
    assert update.await_args is not None and update.await_args.kwargs["emoji_use"] == level
    assert r.json()["emoji_use"] == "some"


def test_me_patch_refuses_an_emoji_level_that_does_not_exist():
    r = TestClient(app_with_user(api_user())).patch(
        "/auth/me", headers={"Authorization": "Bearer tok"}, json={"emoji_use": "lots"}
    )
    assert r.status_code == 422


@pytest.mark.parametrize(
    "column, value, stored",
    [
        # The owner's defaults for a new account (2026-11-11, migration 0130).
        ("response_tone", "professional", "professional"),
        ("emoji_use", "more", "more"),
        # Sensitive memory off for every account (owner, 2026-11-30, migration 0142).
        ("memory_include_sensitive", False, "false"),
        ("push_engagement_enabled", True, "true"),
        ("quiet_hours_enabled", True, "true"),
    ],
)
def test_a_new_account_starts_with_the_owners_defaults(column, value, stored):
    from app.models.orm import User

    col = User.__table__.c[column]
    assert col.default.arg == value and col.server_default.arg == stored


def test_me_patch_invalidates_memory_cache_on_the_sensitive_switch():
    """Include sensitive topics decides which saved facts a prompt may use: a cached
    block from before the switch must not outlive it (pre-launch review B2)."""
    user = api_user()
    user.memory_include_sensitive = True
    app = app_with_user(user)
    invalidate_mock = AsyncMock()

    with (
        patch("app.modules.account.lifecycle.users_repo.update", AsyncMock(return_value=user)),
        patch("app.modules.memory.cache.invalidate_memory_block", invalidate_mock),
    ):
        client = TestClient(app)
        r = client.patch(
            "/auth/me",
            headers={"Authorization": "Bearer tok"},
            json={"memory_include_sensitive": False},
        )

    assert r.status_code == 200
    invalidate_mock.assert_awaited_once_with(user.id)


def test_me_patch_invalidates_memory_cache_on_toggle():
    user = api_user()
    user.memory_enabled = True
    app = app_with_user(user)
    invalidate_mock = AsyncMock()

    with (
        patch("app.modules.account.lifecycle.users_repo.update", AsyncMock(return_value=user)),
        patch(
            "app.modules.memory.cache.invalidate_memory_block",
            invalidate_mock,
        ),
    ):
        client = TestClient(app)
        r = client.patch(
            "/auth/me",
            headers={"Authorization": "Bearer tok"},
            json={"memory_enabled": False},
        )

    assert r.status_code == 200
    invalidate_mock.assert_awaited_once_with(user.id)


def test_me_patch_skips_memory_invalidation_when_unchanged():
    user = api_user()
    user.memory_enabled = True
    app = app_with_user(user)
    invalidate_mock = AsyncMock()

    with (
        patch("app.modules.account.lifecycle.users_repo.update", AsyncMock(return_value=user)),
        patch(
            "app.modules.memory.cache.invalidate_memory_block",
            invalidate_mock,
        ),
    ):
        client = TestClient(app)
        r = client.patch(
            "/auth/me",
            headers={"Authorization": "Bearer tok"},
            json={"memory_enabled": True},
        )

    assert r.status_code == 200
    invalidate_mock.assert_not_called()


def test_me_returns_ai_data_consent_time():
    agreed = datetime(2026, 10, 19, 12, 0, tzinfo=UTC)
    client = TestClient(app_with_user(api_user(ai_data_consent_at=agreed)))
    r = client.get("/auth/me", headers={"Authorization": "Bearer tok"})
    assert r.status_code == 200
    assert r.json()["ai_data_consent_at"] == "2026-10-19T12:00:00Z"

    client = TestClient(app_with_user(api_user()))
    me = client.get("/auth/me", headers={"Authorization": "Bearer tok"}).json()
    assert me["ai_data_consent_at"] is None


def _patch_capturing_fields(
    body: dict[str, object], user: MagicMock | None = None
) -> tuple[int, dict[str, object]]:
    user = user or api_user()
    app = app_with_user(user)
    captured: dict[str, object] = {}

    async def capture(_session, _user, **fields):
        captured.update(fields)
        return user

    with (
        patch("app.modules.account.lifecycle.users_repo.update", AsyncMock(side_effect=capture)),
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
    ):
        r = TestClient(app).patch("/auth/me", headers={"Authorization": "Bearer tok"}, json=body)
    return r.status_code, captured


# Data controls' two switches (owner, 2026-12-06): each PATCH saves its own column, and the
# account the phone reads back carries both, so a switch never snaps back after a save.
@pytest.mark.parametrize("field", ["web_search_enabled", "image_search_enabled"])
def test_me_patch_saves_each_search_switch_alone_and_reads_it_back(field):
    status, captured = _patch_capturing_fields({field: False})
    assert status == 200
    assert captured == {field: False}
    out = UserOut.model_validate(api_user(**{field: False})).model_dump()
    other = ({"web_search_enabled", "image_search_enabled"} - {field}).pop()
    assert out[field] is False and out[other] is True


def test_me_patch_records_ai_data_consent_at_the_server_clock():
    before = datetime.now(UTC)
    status, captured = _patch_capturing_fields({"ai_data_consent": True})
    assert status == 200
    assert "ai_data_consent" not in captured
    stored = captured["ai_data_consent_at"]
    assert isinstance(stored, datetime) and before <= stored <= datetime.now(UTC)


def test_me_patch_withdraws_ai_data_consent():
    status, captured = _patch_capturing_fields({"ai_data_consent": False})
    assert status == 200
    assert captured["ai_data_consent_at"] is None


def test_me_patch_ignores_a_client_supplied_consent_time():
    status, captured = _patch_capturing_fields(
        {"ai_data_consent_at": "2000-01-01T00:00:00Z", "name": "Ada"}
    )
    assert status == 200
    assert "ai_data_consent_at" not in captured
    assert captured["name"] == "Ada"


# The Location switch: on, off, or never chosen, which the phone asks about.
@pytest.mark.parametrize(
    "enabled, chosen_at, expected",
    [
        (False, None, None),
        (False, datetime(2026, 11, 8, tzinfo=UTC), False),
        (True, datetime(2026, 11, 8, tzinfo=UTC), True),
        # Turned on before the choice was recorded: on stays on.
        (True, None, True),
    ],
)
def test_me_reports_a_never_chosen_location_switch_as_null(enabled, chosen_at, expected):
    user = api_user(location_enabled=enabled, location_chosen_at=chosen_at)
    me = TestClient(app_with_user(user)).get("/auth/me", headers={"Authorization": "Bearer tok"})
    assert me.status_code == 200
    assert me.json()["location_enabled"] is expected


@pytest.mark.parametrize("enabled", [True, False])
def test_me_patch_records_the_location_choice_at_the_server_clock(enabled):
    before = datetime.now(UTC)
    status, captured = _patch_capturing_fields({"location_enabled": enabled})
    assert status == 200
    assert captured["location_enabled"] is enabled
    stored = captured["location_chosen_at"]
    assert isinstance(stored, datetime) and before <= stored <= datetime.now(UTC)


def test_me_patch_refuses_a_null_location_switch():
    status, captured = _patch_capturing_fields({"location_enabled": None})
    assert status == 422
    assert captured == {}


def test_me_patch_leaves_the_location_choice_alone_otherwise():
    status, captured = _patch_capturing_fields(
        {"location": "Oakland, CA", "location_chosen_at": "2000-01-01T00:00:00Z"},
        user=api_user(location_enabled=True),
    )
    assert status == 200
    assert set(captured) == {"location", "location_saved_at"}
    assert captured["location"] == "Oakland, CA"


@pytest.mark.parametrize(
    "switch_on, body, saved",
    [
        # A background save that lands after the user turned Location off.
        (False, {"location": "Oakland, CA"}, False),
        (True, {"location": "Oakland, CA", "location_enabled": False}, False),
        # Turning it on with the place, from a switch that was off.
        (False, {"location": "Oakland, CA", "location_enabled": True}, True),
    ],
)
def test_me_patch_saves_a_place_only_while_location_is_on(switch_on, body, saved):
    """Review, 2026-11-09: a place sent after the switch went off came back, newly dated."""
    status, captured = _patch_capturing_fields(body, user=api_user(location_enabled=switch_on))
    assert status == 200
    assert ("location" in captured) is saved
    assert ("location_saved_at" in captured) is saved


@pytest.mark.parametrize("place", ["Oakland, CA", None])
def test_me_patch_dates_the_place_the_phone_saves(place):
    """A turn trusts a saved place only while it is recent: San Francisco saved in the
    morning answered the weather in New York that evening (review, 2026-11-09)."""
    before = datetime.now(UTC)
    status, captured = _patch_capturing_fields(
        {"location": place, "location_saved_at": "2000-01-01T00:00:00Z"},
        user=api_user(location_enabled=True),
    )
    assert status == 200
    stored = captured["location_saved_at"]
    if place is None:
        assert stored is None
    else:
        assert isinstance(stored, datetime) and before <= stored <= datetime.now(UTC)


def test_me_patch_rejects_blank_name():
    user = api_user()
    client = TestClient(app_with_user(user))
    r = client.patch(
        "/auth/me",
        headers={"Authorization": "Bearer tok"},
        json={"name": "   "},
    )
    assert r.status_code == 422


def test_me_patch_persists_custom_instructions_and_blank_clears():
    user = api_user()
    app = app_with_user(user)
    captured: dict[str, object] = {}

    async def capture(_session, _user, **fields):
        captured.update(fields)
        return user

    with (
        patch("app.modules.account.lifecycle.users_repo.update", AsyncMock(side_effect=capture)),
        # The global REST rate limiter reads the real Redis; disable it so this
        # test is deterministic regardless of local Redis state.
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
    ):
        client = TestClient(app)
        r = client.patch(
            "/auth/me",
            headers={"Authorization": "Bearer tok"},
            json={"custom_instructions": "  Always answer in bullet points.  "},
        )
    assert r.status_code == 200
    assert captured["custom_instructions"] == "Always answer in bullet points."

    # An empty/whitespace value normalizes to None (clears the field).
    with (
        patch("app.modules.account.lifecycle.users_repo.update", AsyncMock(side_effect=capture)),
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
    ):
        r2 = client.patch(
            "/auth/me",
            headers={"Authorization": "Bearer tok"},
            json={"custom_instructions": "   "},
        )
    assert r2.status_code == 200
    assert captured["custom_instructions"] is None


def test_me_patch_accepts_supported_locale_and_normalizes():
    user = api_user()
    app = app_with_user(user)
    captured: dict[str, object] = {}

    async def capture(_session, _user, **fields):
        captured.update(fields)
        return user

    with (
        patch("app.modules.account.lifecycle.users_repo.update", AsyncMock(side_effect=capture)),
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
    ):
        client = TestClient(app)
        # "es-MX" normalizes to "es" (split on -, lowercased) — a supported code.
        r = client.patch(
            "/auth/me",
            headers={"Authorization": "Bearer tok"},
            json={"locale": "es-MX"},
        )
    assert r.status_code == 200
    assert captured["locale"] == "es"


def test_me_patch_rejects_unsupported_locale():
    user = api_user()
    app = app_with_user(user)

    with (
        patch("app.modules.account.lifecycle.users_repo.update", AsyncMock()) as update,
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
    ):
        client = TestClient(app)
        r = client.patch(
            "/auth/me",
            headers={"Authorization": "Bearer tok"},
            json={"locale": "klingon"},
        )
    assert r.status_code == 422
    update.assert_not_awaited()
    assert "Unsupported locale" in r.text


def test_me_patch_treats_empty_locale_as_noop():
    """An empty/whitespace locale string is treated as unset (no change),
    matching the custom_instructions blank-clears behavior — not stored as ''."""
    user = api_user()
    app = app_with_user(user)
    captured: dict[str, object] = {}

    async def capture(_session, _user, **fields):
        captured.update(fields)
        return user

    with (
        patch("app.modules.account.lifecycle.users_repo.update", AsyncMock(side_effect=capture)),
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
    ):
        client = TestClient(app)
        r = client.patch(
            "/auth/me",
            headers={"Authorization": "Bearer tok"},
            json={"locale": "   "},
        )
    assert r.status_code == 200
    # locale should not be passed through to the update (treated as no-change).
    assert "locale" not in captured or captured.get("locale") is None


# ── dev login ──────────────────────────────────────────────────────────────────


def test_dev_login():
    from app.models.schemas import AuthResponse, UserOut

    uid = uuid4()
    fake_user_out = UserOut(
        id=uid,
        email="dev@recall.local",
        name="Dev",
        avatar_url=None,
        default_model="auto",
        plan="free",
        enabled_models=None,
        memory_enabled=True,
        created_at=datetime(2024, 1, 1),
    )
    fake_resp = AuthResponse(
        access_token="fake-token",
        refresh_token="fake-refresh",
        user=fake_user_out,
    )

    app = create_app()
    from app.core.deps import get_settings_dep

    app.dependency_overrides[get_settings_dep] = lambda: Settings(
        dev_auth_enabled=True,
        dev_auth_allow_remote=True,
        jwt_secret="test-secret-32-chars-long-enough!!",
    )

    with (
        patch("app.modules.account.api.auth_service.login_dev", AsyncMock(return_value=fake_resp)),
        patch(
            "app.modules.account.signin_limit.allow_request_unless_down",
            AsyncMock(return_value=True),
        ),
    ):
        client = TestClient(app)
        r = client.post(
            "/auth/dev",
            json={"email": "dev@recall.local", "name": "Dev"},
        )
    assert r.status_code == 200
    assert r.json()["access_token"] == "fake-token"


@pytest.mark.parametrize("email", ["not-an-email", "a@b", "a b@c.com", "@x.com", ""])
def test_dev_login_refuses_what_is_not_an_email(email: str):
    """Dev login made an account for "not-an-email"; it takes only an address's shape."""
    app = create_app()
    from app.core.deps import get_settings_dep

    app.dependency_overrides[get_settings_dep] = lambda: Settings(dev_auth_enabled=True)
    with (
        patch("app.modules.account.api.auth_service.login_dev", AsyncMock()) as login,
        patch(
            "app.modules.account.signin_limit.allow_request_unless_down",
            AsyncMock(return_value=True),
        ),
    ):
        r = TestClient(app).post("/auth/dev", json={"email": email, "name": "X"})
    assert r.status_code == 422
    login.assert_not_awaited()


def test_dev_login_disabled_returns_403():
    app = create_app()
    from app.core.deps import get_settings_dep

    app.dependency_overrides[get_settings_dep] = lambda: Settings(dev_auth_enabled=False)
    client = TestClient(app)
    r = client.post("/auth/dev", json={"email": "x@x.com", "name": "X"})
    assert r.status_code == 403


def test_dev_login_rate_limited_returns_429():
    """Dev login shares the per-IP rate limit pattern of Google/Apple so a
    single client can't mint arbitrary accounts or credential-stuff when dev
    auth is on."""
    app = create_app()
    from app.core.deps import get_settings_dep

    app.dependency_overrides[get_settings_dep] = lambda: Settings(
        dev_auth_enabled=True, jwt_secret="test-secret-32-chars-long-enough!!"
    )
    with (
        patch("app.modules.account.api.auth_service.login_dev", AsyncMock()),
        patch(
            "app.modules.account.signin_limit.allow_request_unless_down",
            AsyncMock(return_value=False),
        ),
    ):
        client = TestClient(app)
        r = client.post("/auth/dev", json={"email": "x@x.com", "name": "X"})
    assert r.status_code == 429
    assert r.json()["detail"]["code"] == "sign_in_rate_limited"


def test_dev_login_refuses_non_loopback_without_allow_remote():
    """A dev config accidentally exposed on a public host must not mint
    accounts for remote callers. /auth/dev returns 404 (not 403 — don't leak
    that the endpoint exists) unless DEV_AUTH_ALLOW_REMOTE is explicitly set.
    The TestClient's peer is "testclient", which is not loopback."""
    app = create_app()
    from app.core.deps import get_settings_dep

    app.dependency_overrides[get_settings_dep] = lambda: Settings(
        dev_auth_enabled=True,
        dev_auth_allow_remote=False,
        jwt_secret="test-secret-32-chars-long-enough!!",
    )
    with (
        patch("app.modules.account.api.auth_service.login_dev", AsyncMock()) as login_dev,
        patch(
            "app.modules.account.signin_limit.allow_request_unless_down",
            AsyncMock(return_value=True),
        ),
    ):
        client = TestClient(app)
        r = client.post("/auth/dev", json={"email": "x@x.com", "name": "X"})
    assert r.status_code == 404
    # Account minting must never run for a refused remote request.
    login_dev.assert_not_called()


def test_dev_login_ignores_spoofed_loopback_forwarded_ip():
    """Fly-Client-IP / XFF must not bypass the peer loopback guard."""
    app = create_app()
    from app.core.deps import get_settings_dep

    app.dependency_overrides[get_settings_dep] = lambda: Settings(
        dev_auth_enabled=True,
        dev_auth_allow_remote=False,
        trust_x_forwarded_for=True,
        trusted_proxy_cidrs="0.0.0.0/0",
        jwt_secret="test-secret-32-chars-long-enough!!",
    )
    with (
        patch("app.modules.account.api.auth_service.login_dev", AsyncMock()) as login_dev,
        patch(
            "app.modules.account.signin_limit.allow_request_unless_down",
            AsyncMock(return_value=True),
        ),
    ):
        client = TestClient(app)
        r = client.post(
            "/auth/dev",
            json={"email": "x@x.com", "name": "X"},
            headers={"Fly-Client-IP": "127.0.0.1", "X-Forwarded-For": "127.0.0.1"},
        )
    assert r.status_code == 404
    login_dev.assert_not_called()


def test_revenuecat_webhook_503_when_no_auth_and_no_dev_opt_in():
    """Webhook auth must never be skipped based on `environment` alone — a
    dev config on a public host would let anyone grant themselves Pro. With
    no shared secret and no explicit DEV_ALLOW_UNAUTHED_WEBHOOKS, return 503."""
    app = create_app()
    from app.core.deps import get_settings_dep

    app.dependency_overrides[get_settings_dep] = lambda: Settings(
        environment="development",
        revenuecat_webhook_auth="",
        dev_allow_unauthed_webhooks=False,
    )
    client = TestClient(app)
    r = client.post("/webhooks/revenuecat", json={"event": {"type": "TEST"}})
    assert r.status_code == 503


def test_revenuecat_webhook_rejects_oversized_body():
    app = create_app()
    from app.core.deps import get_settings_dep

    app.dependency_overrides[get_settings_dep] = lambda: Settings(
        environment="development",
        revenuecat_webhook_auth="whsec-secret",
        dev_allow_unauthed_webhooks=False,
    )
    client = TestClient(app)
    r = client.post(
        "/webhooks/revenuecat",
        content=b"x" * (65 * 1024),
        headers={
            "Authorization": "whsec-secret",
            "Content-Type": "application/json",
        },
    )
    assert r.status_code == 413


@pytest.mark.parametrize(
    "patch_body, stored",
    [
        ({"push_answers_enabled": False}, {"push_answers_enabled": False}),
        ({"push_suggestions_enabled": False}, {"push_engagement_enabled": False}),
        (
            {"push_engagement_enabled": False},
            {"push_engagement_enabled": False, "push_answers_enabled": False},
        ),
        (
            {"push_engagement_enabled": True},
            {"push_engagement_enabled": True, "push_answers_enabled": True},
        ),
        # Review of #3156: the combined switch and a kind's own field in one body; the
        # kind's own field wins for its column.
        (
            {"push_engagement_enabled": True, "push_answers_enabled": False},
            {"push_engagement_enabled": True, "push_answers_enabled": False},
        ),
        (
            {"push_engagement_enabled": False, "push_suggestions_enabled": True},
            {"push_engagement_enabled": True, "push_answers_enabled": False},
        ),
        (
            {"push_answers_enabled": True, "push_suggestions_enabled": False},
            {"push_answers_enabled": True, "push_engagement_enabled": False},
        ),
    ],
)
def test_answer_alerts_and_suggestions_can_be_saved_separately(patch_body, stored):
    user = api_user()

    async def save(_session, account, **kwargs):
        assert kwargs == stored
        for key, value in kwargs.items():
            setattr(account, key, value)
        return account

    with patch("app.modules.account.lifecycle.users_repo.update", save):
        response = TestClient(app_with_user(user)).patch(
            "/auth/me", headers={"Authorization": "Bearer tok"}, json=patch_body
        )
    assert response.status_code == 200
    body = response.json()
    assert body["push_answers_enabled"] is user.push_answers_enabled
    assert body["push_suggestions_enabled"] is user.push_engagement_enabled
    assert body["push_engagement_enabled"] is (
        user.push_answers_enabled or user.push_engagement_enabled
    )


@pytest.mark.parametrize("suggestions", [True, False])
@pytest.mark.parametrize("answers", [True, False])
def test_the_account_and_its_export_show_the_same_push_switches(suggestions, answers):
    """Review of #3156: the account response and the data export each worked the combined
    switch out on their own; both read ``exposed_push_preferences`` now."""
    from app.models.schemas.auth import UserOut
    from app.modules.account.export import _user_payload

    user = api_user()
    user.push_engagement_enabled = suggestions  # the suggestions column
    user.push_answers_enabled = answers
    names = ("push_suggestions_enabled", "push_answers_enabled", "push_engagement_enabled")
    shown = UserOut.model_validate(user).model_dump()
    exported = _user_payload(user)
    expected = {
        "push_suggestions_enabled": suggestions,
        "push_answers_enabled": answers,
        "push_engagement_enabled": suggestions or answers,
    }
    assert {name: shown[name] for name in names} == expected
    assert {name: exported[name] for name in names} == expected
