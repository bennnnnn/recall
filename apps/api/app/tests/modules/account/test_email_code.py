"""Sign-in by an emailed code: ``POST /auth/email/start`` and ``POST /auth/email/code``.

Every request goes through the whole app over fakeredis, so the limits, the code store and
the session are real; the users table and the email provider are faked.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from redis import exceptions as redis_exc

from app.core.access_tokens import decode_access_token
from app.core.config import Settings
from app.core.db import get_db
from app.core.deps import get_redis, get_settings_dep
from app.gateways import email_gateway
from app.gateways.email_gateway import EmailOutcome, EmailResult
from app.main import create_app
from app.models.schemas import UserOut
from app.modules.account import email_code, email_code_copy
from app.modules.account import service as auth_service
from app.repositories import users as users_repo
from app.tests.fakes import fake_session, make_user

_SECRET = "test-secret-32-chars-long-enough!!"
_SETTINGS = Settings(jwt_secret=_SECRET)
_ADDRESS = "maya@example.com"


@dataclass
class Mail:
    """What the app mailed, and what the provider answers next."""

    sent: list[dict[str, Any]] = field(default_factory=list)
    outcome: EmailOutcome = EmailOutcome.SENT

    async def deliver(self, settings: Settings, **message: Any) -> EmailResult:
        self.sent.append(message)
        return EmailResult(self.outcome)

    def code(self) -> str:
        match = re.search(r"\b(\d{6})\b", self.sent[-1]["text"])
        assert match is not None
        return match.group(1)


@dataclass
class EmailSignIn:
    app: Any
    mail: Mail
    accounts: dict[str, Any]
    created: AsyncMock

    def client(self, address: str = "203.0.113.7") -> TestClient:
        return TestClient(self.app, client=(address, 50000))


def _app(settings: Settings, fake_redis: Any) -> Any:
    async def db() -> Any:
        yield fake_session()

    app = create_app()
    app.dependency_overrides[get_settings_dep] = lambda: settings
    app.dependency_overrides[get_redis] = lambda: fake_redis
    app.dependency_overrides[get_db] = db
    return app


def _user_out(user: Any) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        name=None,
        avatar_url=None,
        plan=user.plan,
        memory_enabled=True,
        created_at=datetime(2026, 12, 22),
    )


@pytest.fixture
def signin(fake_redis) -> Iterator[EmailSignIn]:
    """One account, made with Apple, at ``Maya@Example.com``."""
    account = make_user(email="Maya@Example.com", apple_sub="apple-1", google_sub=None)
    accounts = {"maya@example.com": account}
    mail = Mail()
    created = AsyncMock()

    async def by_address(session: Any, address: str) -> Any:
        return accounts.get(address)

    async def by_id(session: Any, user_id: Any) -> Any:
        return next((user for user in accounts.values() if user.id == user_id), None)

    with (
        patch.object(users_repo, "get_by_address", by_address),
        patch.object(users_repo, "get_by_id", by_id),
        patch.object(users_repo, "create", created),
        patch.object(email_gateway, "deliver_email", mail.deliver),
        patch.object(auth_service.UserOut, "model_validate", side_effect=_user_out),
        patch("app.core.rest_rate_limit.get_redis_client", return_value=fake_redis),
    ):
        yield EmailSignIn(_app(_SETTINGS, fake_redis), mail, accounts, created)


def _start(client: TestClient, email: str = _ADDRESS, **extra: Any) -> Any:
    return client.post("/auth/email/start", json={"email": email, **extra})


def _redeem(client: TestClient, code: str, email: str = _ADDRESS) -> Any:
    return client.post("/auth/email/code", json={"email": email, "code": code})


# ── the code ───────────────────────────────────────────────────────────────────


def test_a_code_signs_in_to_the_account_that_holds_the_address(signin):
    client = signin.client()
    assert _start(client).json() == {"next": "code"}
    assert signin.mail.sent[-1]["to"] == "Maya@Example.com"
    response = _redeem(client, signin.mail.code())
    assert response.status_code == 200
    account = signin.accounts[_ADDRESS]
    assert decode_access_token(response.json()["access_token"], _SETTINGS) == account.id
    signin.created.assert_not_awaited()


def test_the_address_is_found_whatever_its_case(signin):
    client = signin.client()
    _start(client, email="  MAYA@example.COM ")
    assert _redeem(client, signin.mail.code(), email="maya@EXAMPLE.com").status_code == 200


async def test_the_code_is_in_the_subject_and_redis_holds_only_digests(signin, fake_redis):
    _start(signin.client())
    code = signin.mail.code()
    assert code in signin.mail.sent[-1]["subject"]
    keys = [key async for key in fake_redis.scan_iter("auth:email_code*")]
    assert keys and all(_ADDRESS not in str(key) for key in keys)
    values = [str(await fake_redis.get(key)) for key in keys]
    assert all(code not in value for value in values)


def test_a_code_is_used_once(signin):
    client = signin.client()
    _start(client)
    code = signin.mail.code()
    assert _redeem(client, code).status_code == 200
    again = _redeem(client, code)
    assert again.status_code == 401
    assert again.json()["detail"]["code"] == "email_code_expired"


def test_a_wrong_code_is_refused_and_five_end_the_code(signin):
    client = signin.client()
    _start(client)
    code = signin.mail.code()
    wrong = f"{(int(code) + 1) % 10**6:06d}"
    for _ in range(email_code.MAX_TRIES - 1):
        assert _redeem(client, wrong).json()["detail"]["code"] == "email_code_wrong"
    assert _redeem(client, wrong).json()["detail"]["code"] == "email_code_expired"
    assert _redeem(client, code).json()["detail"]["code"] == "email_code_expired"


def test_a_code_checks_for_no_other_address(signin):
    signin.accounts["sam@example.com"] = make_user(email="sam@example.com")
    client = signin.client()
    _start(client)
    code = signin.mail.code()
    refused = _redeem(client, code, email="sam@example.com")
    assert refused.json()["detail"]["code"] == "email_code_expired"


async def test_a_new_code_replaces_the_last(signin, fake_redis):
    client = signin.client()
    _start(client)
    first = signin.mail.code()
    # A minute on: the send limit lets the next start through.
    async for key in fake_redis.scan_iter("rate:auth:signin:email:*:send:minute"):
        await fake_redis.delete(key)
    _start(client)
    second = signin.mail.code()
    if first != second:
        assert _redeem(client, first).json()["detail"]["code"] == "email_code_wrong"
    assert _redeem(client, second).status_code == 200


def test_no_code_was_asked_for(signin):
    refused = _redeem(signin.client(), "123456")
    assert refused.status_code == 401
    assert refused.json()["detail"]["code"] == "email_code_expired"


def test_a_deleted_account_or_a_changed_address_signs_in_to_nothing(signin):
    client = signin.client()
    _start(client)
    signin.accounts[_ADDRESS].email = "maya.new@example.com"
    assert _redeem(client, signin.mail.code()).json()["detail"]["code"] == "email_code_expired"


# ── an address no account uses ────────────────────────────────────────────────


def test_an_address_with_no_account_is_told_so_and_the_form_answers_the_same(signin):
    client = signin.client()
    answer = _start(client, email="nobody@example.com", locale="es")
    assert answer.status_code == 200
    assert answer.json() == {"next": "code"}
    message = signin.mail.sent[-1]
    assert message["to"] == "nobody@example.com"
    assert message["subject"] == "Iniciar sesión en Raylem"
    assert "account.apple.com" in message["text"]
    assert not re.search(r"\b\d{6}\b", message["text"])
    signin.created.assert_not_awaited()
    refused = _redeem(client, "123456", email="nobody@example.com")
    assert refused.json()["detail"]["code"] == "email_code_expired"


def test_the_code_email_is_in_the_accounts_language(signin):
    signin.accounts[_ADDRESS].locale = "fr"
    _start(signin.client(), locale="es")
    assert signin.mail.sent[-1]["subject"].startswith("Votre code Raylem")


# ── the store-review address ───────────────────────────────────────────────────


def test_the_review_address_asks_its_password_and_gets_no_email(fake_redis, signin):
    from app.core.password_hash import hash_password

    settings = Settings(
        jwt_secret=_SECRET,
        review_login_email="Reviewer@Raylem.app",
        review_login_password_hash=hash_password("the review password"),
    )
    client = TestClient(_app(settings, fake_redis))
    assert _start(client, email="reviewer@raylem.APP").json() == {"next": "password"}
    assert signin.mail.sent == []


# ── sending ───────────────────────────────────────────────────────────────────


async def test_an_unsent_code_answers_503_and_keeps_no_code(signin, fake_redis):
    signin.mail.outcome = EmailOutcome.RETRY
    response = _start(signin.client())
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "email_code_unsent"
    assert [key async for key in fake_redis.scan_iter("auth:email_code*")] == []


def test_a_refused_address_answers_422(signin):
    signin.mail.outcome = EmailOutcome.REJECTED
    response = _start(signin.client(), email="nobody@example.com")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "email_code_undeliverable"


def test_an_address_gets_one_code_a_minute(signin):
    client = signin.client()
    assert _start(client).status_code == 200
    again = _start(client)
    assert again.status_code == 429
    assert again.json()["detail"]["code"] == "sign_in_rate_limited"
    assert len(signin.mail.sent) == 1


def test_one_ip_sends_at_most_its_hour(signin, fake_redis):
    client = signin.client()
    for n in range(30):
        assert _start(client, email=f"n{n}@example.com").status_code == 200
    assert _start(client, email="n30@example.com").status_code == 429


def test_not_an_address_is_refused_before_anything(signin):
    assert _start(signin.client(), email="not-an-email").status_code == 422
    assert signin.mail.sent == []


def test_redis_down_answers_503(signin, fake_redis):
    with patch.object(fake_redis, "set", side_effect=redis_exc.ConnectionError()):
        response = _start(signin.client())
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "sign_in_unavailable"


def test_a_redis_error_while_checking_answers_503(signin, fake_redis):
    with patch.object(fake_redis, "get", AsyncMock(side_effect=redis_exc.ConnectionError())):
        response = _redeem(signin.client(), "123456")
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "sign_in_unavailable"


# ── the lookup ────────────────────────────────────────────────────────────────


def _rows(*users: Any) -> Any:
    result = MagicMock()
    result.scalars.return_value = iter(users)
    return result


@pytest.mark.parametrize(
    "stored, found",
    [
        ((), None),
        (("Maya@Example.com",), 0),
        (("Maya@Example.com", "maya@example.com"), 1),
        (("Maya@Example.com", "MAYA@example.com"), None),
    ],
)
async def test_the_lookup_takes_one_account_or_the_exact_one(stored, found):
    users = [make_user(email=email) for email in stored]
    session = fake_session()
    session.execute.return_value = _rows(*users)
    assert await users_repo.get_by_address(session, _ADDRESS) is (
        None if found is None else users[found]
    )


# ── the copy ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("locale", ["en", "es", "fr", "pt", "ru", "tr", "am", "hi"])
def test_every_app_language_has_its_own_emails(locale):
    subject, html, text = email_code_copy.code_email("042817", locale)
    assert "042817" in subject and "042817" in html and "042817" in text
    no_subject, no_html, no_text = email_code_copy.no_account_email(locale)
    assert "account.apple.com" in no_text and "account.apple.com" in no_html
    if locale != "en":
        assert subject != email_code_copy.code_email("042817", "en")[0]
        assert no_subject != email_code_copy.no_account_email("en")[0]


def test_an_unknown_language_gets_english():
    assert email_code_copy.code_email("1", "xx")[0] == email_code_copy.code_email("1", "en")[0]
