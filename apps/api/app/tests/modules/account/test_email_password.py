"""Accounts with an email and a password (``email_password.py``), over a real database.

The API's limits per IP go through the whole app; everything else through the service.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import SessionLocal
from app.core.deps import get_redis, get_settings_dep
from app.exceptions import AuthenticationError, RedisUnavailableError
from app.main import create_app
from app.models.orm import User, UserPassword
from app.models.schemas import AuthResponse
from app.modules.account import email_code, email_code_store, signin_limit
from app.modules.account import service as auth_service
from app.modules.account import tokens as tokens_service
from app.modules.account.email_authority import AccountExistsError
from app.modules.account.lifecycle import erase_user_rows
from app.modules.account.review_login import PasswordCheckBusyError
from app.repositories import users

pytestmark = pytest.mark.asyncio

_SETTINGS = Settings(email_enabled=False, jwt_secret="test-secret-long-enough-32-chars!!")
_PASSWORD = "seven green boats"
_NEW = "eight blue boats"


def _address(domain: str = "example.com") -> str:
    return f"{uuid4().hex}@{domain}"


async def _sign_up(
    session: AsyncSession, redis: Redis, email: str, password: str = _PASSWORD
) -> AuthResponse:
    return await auth_service.sign_up_with_email(
        session, _SETTINGS, redis, email=email, password=password, locale="fr"
    )


async def _sign_in(
    session: AsyncSession, redis: Redis, email: str, password: str = _PASSWORD
) -> AuthResponse:
    return await auth_service.login_with_password(
        session, _SETTINGS, redis, email=email, password=password
    )


async def _reset(session: AsyncSession, redis: Redis, email: str) -> AuthResponse:
    """The forgotten-password flow, its email's code made here instead of mailed."""
    address = email_code.normal_address(email)
    user = await users.get_by_address(session, address)
    assert user is not None
    code = (_SETTINGS, address, "123456", user.id)
    await email_code_store.stage(redis, *code)
    await email_code_store.finish(redis, *code, sent=True)
    return await auth_service.reset_password(
        session, _SETTINGS, redis, email=email, code="123456", password=_NEW
    )


async def _with_google(session: AsyncSession, redis: Redis, email: str) -> AuthResponse:
    payload = {"sub": uuid4().hex, "email": email, "email_verified": True, "name": "Maya"}
    with patch(
        "app.modules.account.service.verify_google_id_token", AsyncMock(return_value=payload)
    ):
        return await auth_service.login_with_google(session, _SETTINGS, "token", redis)


async def _signed_in(redis: Redis, auth: AuthResponse) -> bool:
    return await tokens_service.refresh_token_user(redis, auth.refresh_token) is not None


async def test_sign_up_makes_an_account_its_password_opens(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email = _address()
    made = await _sign_up(db_session, fake_redis, f"  {email.upper()} ")
    assert made.user.email == email
    assert made.user.sign_in_provider == "email"
    assert made.user.locale == "fr"
    again = await _sign_in(db_session, fake_redis, email.title())
    assert again.user.id == made.user.id
    stored = await db_session.get(UserPassword, made.user.id)
    assert stored is not None and _PASSWORD not in stored.password_hash


async def test_every_miss_is_one_refusal(db_session: AsyncSession, fake_redis: Redis) -> None:
    email, google = _address(), _address("gmail.com")
    await _sign_up(db_session, fake_redis, email)
    await _with_google(db_session, fake_redis, google)
    for address, password in [(email, "wrong"), (_address(), _PASSWORD), (google, _PASSWORD)]:
        with pytest.raises(AuthenticationError) as refused:
            await _sign_in(db_session, fake_redis, address, password)
        assert refused.value.code == "email_sign_in_failed"


async def test_a_taken_address_names_how_its_account_signs_in(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email, google = _address(), _address("gmail.com")
    await _sign_up(db_session, fake_redis, email)
    await _with_google(db_session, fake_redis, google)
    for address, way in [(email, "email"), (google, "google")]:
        with pytest.raises(AccountExistsError) as refused:
            await _sign_up(db_session, fake_redis, address, "someone else's")
        assert refused.value.sign_in_with == way
    # The first password stands.
    assert await _sign_in(db_session, fake_redis, email)
    # A new password by code: that account now signs in with either.
    await _reset(db_session, fake_redis, google)
    with pytest.raises(AccountExistsError) as refused:
        await _sign_up(db_session, fake_redis, google)
    assert refused.value.sign_in_with == "email"


async def test_two_sign_ups_at_once_make_one_account(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email = _address()
    await _sign_up(db_session, fake_redis, email)
    # The second read the table before the first committed.
    with (
        patch.object(auth_service.users_repo, "get_by_address", AsyncMock(return_value=None)),
        pytest.raises(AccountExistsError),
    ):
        await _sign_up(db_session, fake_redis, email)
    assert await _sign_in(db_session, fake_redis, email)


async def test_the_store_review_address_cannot_be_signed_up_with(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email = _address()
    settings = _SETTINGS.model_copy(
        update={"review_login_email": email, "review_login_password_hash": "set"}
    )
    with pytest.raises(AccountExistsError):
        await auth_service.sign_up_with_email(
            db_session, settings, fake_redis, email=email, password=_PASSWORD
        )


# ── the address's owner wins ──────────────────────────────────────────────────


async def test_google_takes_an_address_back_from_whoever_typed_it(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email = _address("gmail.com")
    stranger = await _sign_up(db_session, fake_redis, email)
    owner = await _with_google(db_session, fake_redis, email.upper())
    assert owner.user.id == stranger.user.id
    assert not await _signed_in(fake_redis, stranger)
    assert await _signed_in(fake_redis, owner)
    with pytest.raises(AuthenticationError):
        await _sign_in(db_session, fake_redis, email)


async def test_a_password_set_by_code_stays_beside_google(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email = _address("gmail.com")
    await _sign_up(db_session, fake_redis, email)
    mine = await _reset(db_session, fake_redis, email)
    await _with_google(db_session, fake_redis, email)
    assert await _signed_in(fake_redis, mine)
    assert await _sign_in(db_session, fake_redis, email, _NEW)


async def test_a_google_account_never_joins_an_address_google_does_not_own(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email = _address()
    await _sign_up(db_session, fake_redis, email)
    with pytest.raises(AccountExistsError) as refused:
        await _with_google(db_session, fake_redis, email)
    assert refused.value.sign_in_with == "email"


async def test_a_new_password_ends_the_old_one_and_every_session(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email = _address()
    old = await _sign_up(db_session, fake_redis, email)
    new = await _reset(db_session, fake_redis, email)
    assert new.user.id == old.user.id
    assert not await _signed_in(fake_redis, old)
    assert await _signed_in(fake_redis, new)
    with pytest.raises(AuthenticationError):
        await _sign_in(db_session, fake_redis, email)
    assert await _sign_in(db_session, fake_redis, email, _NEW)


async def test_sessions_that_cannot_be_ended_change_no_password(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email = _address()
    await _sign_up(db_session, fake_redis, email)
    with (
        patch.object(
            tokens_service, "purge_user_sessions", AsyncMock(side_effect=RedisUnavailableError())
        ),
        pytest.raises(RedisUnavailableError),
    ):
        await _reset(db_session, fake_redis, email)
    await db_session.rollback()
    assert await _sign_in(db_session, fake_redis, email)


async def test_deleting_the_account_deletes_its_password(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email = _address()
    made = await _sign_up(db_session, fake_redis, email)
    await erase_user_rows(db_session, made.user.id)
    db_session.expire_all()
    assert await db_session.get(User, made.user.id) is None
    assert await db_session.get(UserPassword, made.user.id) is None


# ── limits ────────────────────────────────────────────────────────────────────


async def test_a_days_wrong_passwords_hold_the_address_until_a_new_one(
    db_session: AsyncSession, fake_redis: Redis, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(signin_limit, "WRONG_PASSWORDS_PER_DAY", 2)
    email = _address()
    await _sign_up(db_session, fake_redis, email)
    for _ in range(2):
        with pytest.raises(AuthenticationError):
            await _sign_in(db_session, fake_redis, email, "a guess")
    with pytest.raises(signin_limit.SignInHeldError) as held:
        await _sign_in(db_session, fake_redis, email)
    assert held.value.wait > 60 * 60
    await _reset(db_session, fake_redis, email)
    assert await _sign_in(db_session, fake_redis, email, _NEW)


def _client(redis: Any) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings_dep] = lambda: _SETTINGS
    app.dependency_overrides[get_redis] = lambda: redis
    return TestClient(app, client=("203.0.113.7", 50000))


@pytest.mark.parametrize(
    "path, limit, code",
    [
        ("/auth/email/signup", "SIGN_UPS_PER_IP_PER_HOUR", "sign_in_try_later"),
        ("/auth/email", "PASSWORD_PER_IP_LIMIT", "sign_in_rate_limited"),
    ],
)
async def test_one_ip_is_limited(
    fake_redis: Redis, monkeypatch: pytest.MonkeyPatch, path: str, limit: str, code: str
) -> None:
    monkeypatch.setattr(signin_limit, limit, 0)
    with patch("app.core.rest_rate_limit.get_redis_client", return_value=fake_redis):
        answer = _client(fake_redis).post(path, json={"email": _address(), "password": _PASSWORD})
    assert answer.status_code == 429
    assert answer.json()["detail"]["code"] == code
    assert int(answer.headers["Retry-After"]) > 0


@pytest.mark.parametrize("path", ["/auth/email/signup", "/auth/email/code"])
async def test_a_short_password_is_refused_and_never_echoed(fake_redis: Redis, path: str) -> None:
    body = {"email": _address(), "code": "123456", "password": "s3cret!"}
    with patch("app.core.rest_rate_limit.get_redis_client", return_value=fake_redis):
        answer = _client(fake_redis).post(path, json=body)
    assert answer.status_code == 422
    assert "s3cret!" not in answer.text


async def test_no_welcome_goes_to_an_address_nobody_proved(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    settings = _SETTINGS.model_copy(update={"email_enabled": True})
    with patch("app.modules.account.service.enqueue_welcome_email", AsyncMock()) as welcome:
        await auth_service.sign_up_with_email(
            db_session, settings, fake_redis, email=_address(), password=_PASSWORD
        )
        welcome.assert_not_awaited()


async def test_a_try_that_finds_no_free_thread_is_refused_not_queued(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email = _address()
    await _sign_up(db_session, fake_redis, email)
    with (
        patch("app.modules.account.email_password.has_room", return_value=False),
        pytest.raises(PasswordCheckBusyError),
    ):
        await _sign_in(db_session, fake_redis, email)


async def test_a_new_password_waits_for_a_sign_in_with_the_old_one_and_ends_it(
    fake_redis: Redis,
) -> None:
    """The old password checked just before it is replaced must not leave a session behind."""
    email = _address()
    async with SessionLocal() as signing_in, SessionLocal() as resetting:
        made = await _sign_up(signing_in, fake_redis, email)
        old = await _sign_in(signing_in, fake_redis, email)
        reset = asyncio.create_task(_reset(resetting, fake_redis, email))
        await asyncio.sleep(0.3)
        assert not reset.done()
        await signing_in.rollback()
        new = await reset
        await erase_user_rows(resetting, made.user.id)
        await resetting.commit()
    assert new.user.id == made.user.id
    assert not await _signed_in(fake_redis, old)
    assert await _signed_in(fake_redis, new)


async def test_password_tries_never_hold_up_a_new_password(
    db_session: AsyncSession, fake_redis: Redis
) -> None:
    email = _address()
    await _sign_up(db_session, fake_redis, email)
    with pytest.raises(signin_limit.SignInLimitedError):
        for _ in range(signin_limit.PER_IDENTITY_LIMIT + 1):
            await _sign_in(db_session, fake_redis, email)
    assert (await _reset(db_session, fake_redis, email)).user.email == email
