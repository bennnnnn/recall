"""The store-review sign-in, ``POST /auth/email``: one account, off unless configured.

Every request goes through the whole app over fakeredis, so the limits and the session
are real; only the users table is faked.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core import password_hash
from app.core.access_tokens import decode_access_token
from app.core.config import Settings
from app.core.db import get_db
from app.core.deps import get_redis, get_settings_dep
from app.core.production_checks import review_login_errors
from app.main import create_app
from app.models.schemas import UserOut
from app.modules.account import review_login, signin_limit
from app.modules.account import service as auth_service
from app.modules.account import tokens as tokens_service
from app.tests.fakes import fake_session, make_user

_EMAIL = "Reviewer@Raylem.app"
_PASSWORD = "correct horse battery staple"
# Fixed, not made per run: parametrize ids must be the same on every xdist worker.
_HASH = "scrypt$16384$8$1$6TNAr7FEaKnUjwgbkZ-72w$bt4xn40dDAgkA0mFUs2Q07BNsEPBn_dIUEwGCx24TWM"
_SECRET = "test-secret-32-chars-long-enough!!"
_ON = Settings(jwt_secret=_SECRET, review_login_email=_EMAIL, review_login_password_hash=_HASH)


@dataclass
class Review:
    """The app, and the account calls sign-in made."""

    app: Any
    accounts_read: AsyncMock
    created: AsyncMock

    def client(self, address: str = "203.0.113.7") -> TestClient:
        return TestClient(self.app, client=(address, 50000))


def _app(settings: Settings, fake_redis: Any, accounts_read: AsyncMock) -> Any:
    async def db() -> Any:
        yield fake_session()

    app = create_app()
    app.dependency_overrides[get_settings_dep] = lambda: settings
    app.dependency_overrides[get_redis] = lambda: fake_redis
    app.dependency_overrides[get_db] = db
    return app


@pytest.fixture
def review(fake_redis) -> Iterator[Review]:
    """Sign-in on, over an empty users table: the first sign-in makes the account."""
    account = make_user(email=_EMAIL.lower(), google_sub=f"review:{_EMAIL.lower()}")
    accounts_read = AsyncMock(return_value=None)
    created = AsyncMock(return_value=account)
    repo = auth_service.users_repo
    with (
        patch.object(repo, "get_by_google_sub", accounts_read),
        patch.object(repo, "create", created),
        patch.object(repo, "get_by_email", AsyncMock(return_value=None)),
        patch.object(
            auth_service.UserOut,
            "model_validate",
            side_effect=lambda user: UserOut(
                id=user.id,
                email=user.email,
                name=None,
                avatar_url=None,
                plan=user.plan,
                memory_enabled=True,
                created_at=datetime(2026, 12, 6),
            ),
        ),
        patch("app.core.rest_rate_limit.get_redis_client", return_value=fake_redis),
    ):
        yield Review(_app(_ON, fake_redis, accounts_read), accounts_read, created)


def _post(client: TestClient, email: str = _EMAIL, password: str = _PASSWORD) -> Any:
    return client.post("/auth/email", json={"email": email, "password": password})


# ── on and off ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "email, hash_",
    [("", ""), (_EMAIL, ""), ("", _HASH), ("   ", _HASH)],
)
def test_the_route_is_not_there_unless_both_settings_are_set(fake_redis, email, hash_):
    settings = Settings(
        jwt_secret=_SECRET, review_login_email=email, review_login_password_hash=hash_
    )
    accounts_read = AsyncMock()
    client = TestClient(_app(settings, fake_redis, accounts_read))
    response = _post(client)
    assert response.status_code == 404
    assert response.json() == client.post("/auth/no-such-route", json={}).json()
    accounts_read.assert_not_awaited()
    # The login screen's question is answered the same: no link to a refused form.
    assert client.get("/auth/email").status_code == 404


def test_the_login_screen_is_told_the_sign_in_is_on(review):
    response = TestClient(review.app).get("/auth/email")
    assert response.status_code == 204
    assert response.content == b""


def test_the_right_email_and_password_sign_in_to_a_new_free_account(review, fake_redis):
    response = _post(review.client())
    assert response.status_code == 200
    created = review.created.await_args
    assert created is not None
    assert created.kwargs["google_sub"] == "review:reviewer@raylem.app"
    assert created.kwargs["email"] == "reviewer@raylem.app"
    assert response.json()["user"]["plan"] == "free"


async def test_the_session_is_the_same_kind_every_sign_in_mints(review, fake_redis):
    body = _post(review.client(), email="  REVIEWER@raylem.APP ").json()
    user_id = review.created.return_value.id
    assert decode_access_token(body["access_token"], _ON) == user_id
    assert await tokens_service.refresh_token_user(fake_redis, body["refresh_token"]) == user_id


def test_an_existing_review_account_signs_in_without_a_new_one(review):
    review.accounts_read.return_value = review.created.return_value
    assert _post(review.client()).status_code == 200
    review.created.assert_not_awaited()


def test_an_email_another_sign_in_holds_is_never_signed_in_to(review):
    """A misconfigured address (the owner's own Gmail): no way into that account, and no
    500 on the unique email."""
    with patch.object(auth_service.users_repo, "get_by_email", AsyncMock(return_value=make_user())):
        response = _post(review.client())
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "email_sign_in_failed"
    review.created.assert_not_awaited()


# ── one answer for every miss ──────────────────────────────────────────────────


def test_a_wrong_email_and_a_wrong_password_answer_the_same(review):
    client = review.client()
    checks: list[str] = []
    real_verify = password_hash.verify_password

    def verify(password: str, encoded: str) -> bool:
        checks.append(password)
        return real_verify(password, encoded)

    with patch.object(review_login, "verify_password", verify):
        wrong_email = _post(client, email="someone@raylem.app")
        wrong_password = _post(client, password="not the password")
        both = _post(client, email="someone@raylem.app", password="nope")
    assert wrong_email.status_code == wrong_password.status_code == both.status_code == 401
    assert wrong_email.json() == wrong_password.json() == both.json()
    assert wrong_email.json()["detail"]["code"] == "email_sign_in_failed"
    # The hash is checked for a wrong email too: it takes as long as a wrong password.
    assert checks == [_PASSWORD, "not the password", "nope"]
    review.accounts_read.assert_not_awaited()


def test_the_password_reaches_no_log_line(review, caplog):
    with caplog.at_level(logging.DEBUG):
        _post(review.client(), password="hunter2-but-longer")
        _post(review.client())
    assert "hunter2-but-longer" not in caplog.text
    assert _PASSWORD not in caplog.text


def test_a_try_while_the_password_thread_is_busy_waits_for_nothing(review):
    """A flood of tries never queues behind one thread, nor Google's verify behind them."""
    with patch.object(review_login, "has_room", return_value=False):
        response = _post(review.client())
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "sign_in_unavailable"
    review.created.assert_not_awaited()


# ── limits ─────────────────────────────────────────────────────────────────────


def test_one_address_is_limited_whatever_email_it_types(review):
    client = review.client()
    codes = [
        _post(client, email=f"guess-{i}@raylem.app").status_code
        for i in range(signin_limit.REVIEW_PER_IP_LIMIT + 1)
    ]
    assert codes == [401] * signin_limit.REVIEW_PER_IP_LIMIT + [429]
    assert _post(review.client("198.51.100.9")).status_code == 200


def test_one_account_is_limited_across_addresses(review):
    codes = [
        _post(review.client(f"198.51.100.{i}"), password="guess").status_code
        for i in range(signin_limit.PER_IDENTITY_LIMIT + 1)
    ]
    assert codes == [401] * signin_limit.PER_IDENTITY_LIMIT + [429]
    refused = _post(review.client("192.0.2.1"))
    assert refused.status_code == 429
    assert refused.json()["detail"]["code"] == "sign_in_rate_limited"
    # Another email from those addresses spends its own budget.
    assert _post(review.client("198.51.100.1"), email="x@raylem.app").status_code == 401


# ── the hash and its settings ──────────────────────────────────────────────────


def test_a_lone_surrogate_in_the_password_is_a_wrong_password(review):
    response = review.client().post(
        "/auth/email",
        content='{"email": "reviewer@raylem.app", "password": "a\\ud800b"}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "email_sign_in_failed"


def test_a_hash_checks_only_its_own_password():
    assert password_hash.verify_password(_PASSWORD, _HASH)
    assert not password_hash.verify_password(_PASSWORD + " ", _HASH)
    assert _HASH != password_hash.hash_password(_PASSWORD)


@pytest.mark.parametrize(
    "encoded",
    [
        "",
        _PASSWORD,
        _HASH.replace("scrypt$", "bcrypt$"),
        _HASH.rsplit("$", 1)[0],
        _HASH.replace("$16384$", "$1048576$"),
        _HASH.replace("$16384$", "$1000$"),
        _HASH.replace("$16384$", "$2$"),
        _HASH.replace("$16384$8$", "$65536$1$"),
        _HASH.replace("$8$1$", "$8$0$"),
        _HASH + "!!",
    ],
)
def test_a_line_that_is_no_hash_matches_nothing(encoded):
    assert not password_hash.is_password_hash(encoded)
    assert not password_hash.verify_password(_PASSWORD, encoded)


@pytest.mark.parametrize(
    "email, hash_, refused",
    [
        ("", "", False),
        (_EMAIL, _HASH, False),
        (_EMAIL, "", True),
        ("", _HASH, True),
        (_EMAIL, _PASSWORD, True),
    ],
)
def test_production_refuses_half_a_review_account_or_a_pasted_password(email, hash_, refused):
    assert bool(review_login_errors(email, hash_)) is refused


def test_the_owners_script_prints_a_hash_of_the_password_typed(capsys):
    from app.modules.account import review_password

    with patch.object(review_password.getpass, "getpass", side_effect=[_PASSWORD, _PASSWORD]):
        assert review_password.main() == 0
    printed = capsys.readouterr().out.strip()
    assert password_hash.verify_password(_PASSWORD, printed)
    assert _PASSWORD not in printed


@pytest.mark.parametrize("typed", [["short", "short"], [_PASSWORD, _PASSWORD + "x"]])
def test_the_owners_script_refuses_a_short_or_mistyped_password(capsys, typed):
    from app.modules.account import review_password

    with patch.object(review_password.getpass, "getpass", side_effect=typed):
        assert review_password.main() == 1
    assert capsys.readouterr().out == ""
