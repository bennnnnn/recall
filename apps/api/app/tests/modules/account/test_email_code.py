"""Sign-in by an emailed code: ``POST /auth/email/start`` and ``POST /auth/email/code``.

Every request goes through the whole app over fakeredis, so the limits, the code store and
the session are real; the users table and the email provider are faked.
"""

from __future__ import annotations

import asyncio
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
from app.exceptions import AuthenticationError
from app.gateways import email_gateway
from app.gateways.email_gateway import EmailOutcome, EmailResult
from app.main import create_app
from app.models.schemas import UserOut
from app.modules.account import (
    email_code,
    email_code_copy,
    email_code_pace,
    email_code_store,
    passwords_repository,
    signin_limit,
)
from app.modules.account import service as auth_service
from app.repositories import push_tokens as push_tokens_repo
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
    # The provider's answer is lost after the message went out.
    answer_lost: bool = False
    # Runs while the message is out, given its code.
    in_flight: Any = None

    async def deliver(self, settings: Settings, **message: Any) -> EmailResult:
        self.sent.append(message)
        if self.in_flight is not None:
            await self.in_flight(self.code())
        return EmailResult(self.outcome, maybe_delivered=self.answer_lost)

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


@pytest.fixture(autouse=True)
def _no_paced_sends() -> Iterator[None]:
    """Each test starts with no send recorded (``email_code_pace`` keeps the process's)."""
    email_code_pace.forget()
    yield
    email_code_pace.forget()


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
        patch.object(passwords_repository, "save", AsyncMock()),
        patch.object(push_tokens_repo, "delete_for_user", AsyncMock()),
        patch.object(email_gateway, "deliver_email", mail.deliver),
        patch.object(auth_service.UserOut, "model_validate", side_effect=_user_out),
        patch("app.core.rest_rate_limit.get_redis_client", return_value=fake_redis),
    ):
        yield EmailSignIn(_app(_SETTINGS, fake_redis), mail, accounts, created)


def _names_apple_account_page(text: str) -> bool:
    """The email names Apple's account page, as a whole name (no longer host around it)."""
    # A host goes on only in Latin letters, digits, dots and hyphens; a language may join its
    # own word to the name ("በaccount.apple.com").
    return (
        re.search(r"(?<![A-Za-z0-9.-])account\.apple\.com(?![A-Za-z0-9-]|\.[A-Za-z0-9])", text)
        is not None
    )


def _start(client: TestClient, email: str = _ADDRESS, **extra: Any) -> Any:
    return client.post("/auth/email/start", json={"email": email, **extra})


_PASSWORD = "a new password"


def _redeem(client: TestClient, code: str, email: str = _ADDRESS) -> Any:
    body = {"email": email, "code": code, "password": _PASSWORD}
    return client.post("/auth/email/code", json=body)


# ── the code ───────────────────────────────────────────────────────────────────


def test_a_code_signs_in_to_the_account_that_holds_the_address(signin):
    client = signin.client()
    assert _start(client).json() == {"sent": True}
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
    values = [str(await fake_redis.hgetall(key)) for key in keys]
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


def _wrong(code: str) -> str:
    return f"{(int(code) + 1) % 10**6:06d}"


# Tries at once were all compared after one read: a right guess that read the code early
# still signed in after five wrong ones had ended it (review of #3199). Each try is counted,
# in one transaction, before it is compared.
async def test_tries_sent_at_once_are_each_counted_before_any_is_compared(signin, fake_redis):
    session = fake_session()
    await email_code.start(session, fake_redis, _SETTINGS, _ADDRESS, None)
    code = signin.mail.code()
    # All seven read the code before any writes; the right guess then waits for the rest.
    real, together, rest_done, made = fake_redis.pipeline, asyncio.Barrier(7), asyncio.Event(), []

    def pipeline(*args: Any, **kwargs: Any) -> Any:
        pipe, n, first = real(*args, **kwargs), len(made), [True]
        made.append(n)
        read = pipe.hgetall

        async def hgetall(key: Any) -> Any:
            fields = await read(key)
            if first and first.pop():
                await together.wait()
                if n == 6:
                    await rest_done.wait()
            return fields

        pipe.hgetall = hgetall
        return pipe

    async def attempt(guess: str) -> str:
        try:
            await email_code.redeem(session, fake_redis, _SETTINGS, _ADDRESS, guess)
        except AuthenticationError as refused:
            return str(refused.code)
        return "signed_in"

    with patch.object(fake_redis, "pipeline", pipeline):
        wrong = [asyncio.create_task(attempt(_wrong(code))) for _ in range(6)]
        right = asyncio.create_task(attempt(code))
        answers = await asyncio.gather(*wrong)
        rest_done.set()
        late = await right
    assert sorted(answers) == ["email_code_expired"] * 2 + ["email_code_wrong"] * 4
    assert late == "email_code_expired"


# A try that read the old code just before a new one was sent deleted the new one, and the
# old code signed in (Codex review of #3199): the try is read again against the new code.
async def test_a_try_overlapping_a_new_code_is_checked_against_it(signin, fake_redis):
    session = fake_session()
    with patch("secrets.randbelow", side_effect=[111111, 222222]):
        await email_code.start(session, fake_redis, _SETTINGS, _ADDRESS, None)
        real = fake_redis.pipeline
        resent = False

        def pipeline(*args: Any, **kwargs: Any) -> Any:
            pipe = real(*args, **kwargs)
            read = pipe.hgetall

            async def hgetall(key: Any) -> Any:
                nonlocal resent
                fields = await read(key)
                if not resent:
                    resent = True
                    await email_code.start(session, fake_redis, _SETTINGS, _ADDRESS, None)
                return fields

            pipe.hgetall = hgetall
            return pipe

        with (
            patch.object(fake_redis, "pipeline", pipeline),
            pytest.raises(AuthenticationError) as old,
        ):
            await email_code.redeem(session, fake_redis, _SETTINGS, _ADDRESS, "111111")
    assert old.value.code == "email_code_wrong"
    user = await email_code.redeem(session, fake_redis, _SETTINGS, _ADDRESS, "222222")
    assert user is signin.accounts[_ADDRESS]


def test_no_code_was_asked_for(signin):
    refused = _redeem(signin.client(), "123456")
    assert refused.status_code == 401
    assert refused.json()["detail"]["code"] == "email_code_expired"


def test_a_changed_address_signs_in_to_nothing(signin):
    client = signin.client()
    _start(client)
    signin.accounts[_ADDRESS].email = "maya.new@example.com"
    assert _redeem(client, signin.mail.code()).json()["detail"]["code"] == "email_code_expired"


# Only the changed address was tested: the deleted account's branch went unreached
# (review of #3199).
def test_a_deleted_account_signs_in_to_nothing(signin):
    client = signin.client()
    _start(client)
    del signin.accounts[_ADDRESS]
    assert _redeem(client, signin.mail.code()).json()["detail"]["code"] == "email_code_expired"


# ── an address no account uses ────────────────────────────────────────────────


def test_an_address_with_no_account_is_told_so_and_the_form_answers_the_same(signin):
    client = signin.client()
    answer = _start(client, email="nobody@example.com", locale="es")
    assert answer.status_code == 200
    assert answer.json() == {"sent": True}
    message = signin.mail.sent[-1]
    assert message["to"] == "nobody@example.com"
    assert message["subject"] == "Iniciar sesión en Raylem"
    assert _names_apple_account_page(message["text"])
    assert not re.search(r"\b\d{6}\b", message["text"])
    signin.created.assert_not_awaited()


# The code step told the addresses apart: wrong for an account's, expired for one with none
# (review of #3199). An address with no account keeps a code too, never sent.
def test_tries_answer_the_same_whether_or_not_the_address_has_an_account(signin):
    def answers(email: str, guess: str) -> list[str]:
        client = signin.client()
        _start(client, email=email)
        return [
            _redeem(client, guess, email=email).json()["detail"]["code"]
            for _ in range(email_code.MAX_TRIES + 1)
        ]

    # 999999 is neither address's code.
    with patch("secrets.randbelow", return_value=111111):
        account = answers(_ADDRESS, "999999")
        nobody = answers("nobody@example.com", "999999")
    assert nobody == account
    assert account == ["email_code_wrong"] * (email_code.MAX_TRIES - 1) + ["email_code_expired"] * 2


def test_the_code_kept_for_an_address_with_no_account_signs_in_to_nothing(signin):
    client = signin.client()
    with patch("secrets.randbelow", return_value=111111):
        _start(client, email="nobody@example.com")
    refused = _redeem(client, "111111", email="nobody@example.com")
    assert refused.json()["detail"]["code"] == "email_code_expired"
    signin.created.assert_not_awaited()


def test_the_code_email_is_in_the_accounts_language(signin):
    signin.accounts[_ADDRESS].locale = "fr"
    _start(signin.client(), locale="es")
    assert signin.mail.sent[-1]["subject"].startswith("Votre code Raylem")


# ── the store-review address ───────────────────────────────────────────────────


def test_the_review_address_gets_no_email(fake_redis, signin):
    from app.core.password_hash import hash_password

    settings = Settings(
        jwt_secret=_SECRET,
        review_login_email="Reviewer@Raylem.app",
        review_login_password_hash=hash_password("the review password"),
    )
    client = TestClient(_app(settings, fake_redis))
    # Counted as no send: a reviewer back at the sheet within the minute is asked again
    # (review of #3199).
    for _ in range(3):
        assert _start(client, email="reviewer@raylem.APP").json() == {"sent": False}
    assert signin.mail.sent == []


# ── sending ───────────────────────────────────────────────────────────────────


async def test_an_unsent_code_answers_503_and_keeps_no_code(signin, fake_redis):
    signin.mail.outcome = EmailOutcome.RETRY
    response = _start(signin.client())
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "email_code_unsent"
    assert [key async for key in fake_redis.scan_iter("auth:email_code*")] == []


# A send the provider did not take is given back: the next start sends at once
# (review of #3199).
def test_an_unsent_code_spends_no_send(signin):
    client = signin.client()
    signin.mail.outcome = EmailOutcome.RETRY
    assert _start(client).status_code == 503
    signin.mail.outcome = EmailOutcome.SENT
    assert _start(client).status_code == 200
    assert _redeem(client, signin.mail.code()).status_code == 200


async def test_a_refused_address_answers_422(signin, fake_redis):
    signin.mail.outcome = EmailOutcome.REJECTED
    response = _start(signin.client(), email="nobody@example.com")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "email_code_undeliverable"
    with patch("asyncio.sleep", AsyncMock()):
        assert (await email_code_pace.stand_in(fake_redis, _SETTINGS)).sent


# Continue again within the minute (the sheet closed to open the mail app) answered 429 "too
# many tries" and left the code in the inbox unasked for (review of #3199): it sends nothing,
# and asks for the code sent then.
def test_a_second_start_within_the_minute_sends_nothing_and_asks_for_the_code(signin):
    client = signin.client()
    assert _start(client).status_code == 200
    code = signin.mail.code()
    assert _start(client).json() == {"sent": False}
    assert len(signin.mail.sent) == 1
    assert _redeem(client, code).status_code == 200


# Within the minute a code just used (or burned by wrong tries) was pointed at as still working,
# and every try of it answered "expired" (review of #3199): with none live, the start waits out
# the minute.
def test_a_second_start_within_the_minute_after_the_code_was_used_waits_the_minute(signin):
    client = signin.client()
    _start(client)
    assert _redeem(client, signin.mail.code()).status_code == 200
    again = _start(client)
    assert again.status_code == 429
    assert again.json()["detail"]["code"] == "sign_in_rate_limited"
    assert 0 < int(again.headers["Retry-After"]) <= 60
    assert len(signin.mail.sent) == 1


# Resend took the email and the answer was lost: the start answered 503, gave back the hour and
# dropped the code, and the email that arrived answered "That code isn't right" (review of #3199).
async def test_a_code_whose_send_answer_was_lost_still_signs_in(signin, fake_redis):
    client = signin.client()
    signin.mail.outcome, signin.mail.answer_lost = EmailOutcome.RETRY, True
    unsent = _start(client)
    assert unsent.status_code == 503
    assert unsent.json()["detail"]["code"] == "email_code_unsent"
    assert _redeem(client, signin.mail.code()).status_code == 200
    # Only the minute was given back: Send new code works at once, the hour stays counted.
    signin.mail.outcome, signin.mail.answer_lost = EmailOutcome.SENT, False
    assert _start(client).json() == {"sent": True}
    hour = [key async for key in fake_redis.scan_iter("rate:auth:signin:email:*:send:hour")]
    assert [int(await fake_redis.get(key)) for key in hour] == [2]


# Code A was in the inbox; a resend's answer was lost, and keeping the resent code deleted A
# (review of #3199): both now stand.
async def test_a_resend_whose_answer_was_lost_leaves_the_code_already_sent_working(
    signin, fake_redis
):
    client = signin.client()
    _start(client)
    first = signin.mail.code()
    await _next_hour(fake_redis)
    signin.mail.outcome, signin.mail.answer_lost = EmailOutcome.RETRY, True
    assert _start(client).status_code == 503
    assert _redeem(client, first).status_code == 200


def _redeem_now(fake_redis: Any, code: str) -> Any:
    """A try at ``code`` made while the email is still out."""
    return email_code.redeem(fake_session(), fake_redis, _SETTINGS, _ADDRESS, code)


# Keeping a sent code rewrote the hash whatever happened while its email was out: a code used in
# that time could be used again, and one its tries ended came back with five more (review of #3199).
async def test_a_code_used_while_its_email_was_out_is_used_once(signin, fake_redis):
    async def use(code: str) -> None:
        await _redeem_now(fake_redis, code)

    signin.mail.in_flight = use
    client = signin.client()
    assert _start(client).status_code == 200
    assert _redeem(client, signin.mail.code()).json()["detail"]["code"] == "email_code_expired"


async def test_wrong_tries_while_the_email_was_out_count_against_its_code(signin, fake_redis):
    async def guess(code: str) -> None:
        for _ in range(2):
            with pytest.raises(AuthenticationError):
                await _redeem_now(fake_redis, _wrong(code))

    signin.mail.in_flight = guess
    client = signin.client()
    _start(client)
    code = signin.mail.code()
    for _ in range(email_code.MAX_TRIES - 3):
        assert _redeem(client, _wrong(code)).json()["detail"]["code"] == "email_code_wrong"
    assert _redeem(client, _wrong(code)).json()["detail"]["code"] == "email_code_expired"


async def _next_hour(fake_redis: Any) -> None:
    """The address's minute and hour start again."""
    for window in ("minute", "hour"):
        await _next_window(fake_redis, window)


async def _next_window(fake_redis: Any, window: str) -> None:
    async for key in fake_redis.scan_iter(f"rate:auth:signin:email:*:send:{window}"):
        await fake_redis.delete(key)


# A resend the provider failed deleted the code already in the inbox (review of #3199).
async def test_a_failed_resend_leaves_the_code_already_sent_working(signin, fake_redis):
    client = signin.client()
    _start(client)
    code = signin.mail.code()
    await _next_hour(fake_redis)
    signin.mail.outcome = EmailOutcome.RETRY
    assert _start(client).status_code == 503
    assert _redeem(client, code).status_code == 200


# A start that failed before any email (the code store down) kept its send counted: a retry
# within the minute answered 429 (review of #3199).
def test_a_start_that_failed_before_the_email_spends_no_send(signin, fake_redis):
    client = signin.client()
    with _failing(fake_redis, command="HSET"):
        assert _start(client).status_code == 503
    # No email went out for a code the store could not take.
    assert signin.mail.sent == []
    assert _start(client).status_code == 200
    assert len(signin.mail.sent) == 1


# The store failed after the email went out: the user held a code it never kept, and typing it
# counted as a wrong try (review of #3199). The code is staged before the send, so it signs in.
def test_a_code_emailed_before_the_store_failed_still_signs_in(signin, fake_redis):
    client = signin.client()
    with _failing(fake_redis, command="RENAME"):
        assert _start(client).json() == {"sent": True}
    assert _redeem(client, signin.mail.code()).status_code == 200


def test_one_ip_sends_at_most_its_hour(signin, fake_redis):
    client = signin.client()
    for n in range(30):
        assert _start(client, email=f"n{n}@example.com").status_code == 200
    refused = _start(client, email="n30@example.com")
    assert refused.status_code == 429
    assert refused.json()["detail"]["code"] == "email_code_limited"
    assert 60 < int(refused.headers["Retry-After"]) <= 60 * 60


# An IP past its own budget spent each address's sends it named (review of #3199).
def test_an_ip_past_its_budget_spends_no_addresss_sends(signin):
    client = signin.client()
    for n in range(30):
        _start(client, email=f"n{n}@example.com")
    assert _start(client).status_code == 429
    assert _start(signin.client("198.51.100.9")).status_code == 200


# Ten starts a day locked the owner out for the day with no guess made (review of #3199): the
# day's bound is on wrong codes, so sending alone locks no one out.
async def test_sending_alone_never_locks_an_address_out(signin, fake_redis):
    for n in range(12):
        await _next_hour(fake_redis)
        assert _start(signin.client(f"198.51.100.{n}")).status_code == 200


# Five starts at the top of each hour kept the owner from a code for the rest of it, the last
# code long expired (review of #3199): past the hour a start points at the code still live, and
# sends one only when none is.
async def test_starts_for_an_address_never_keep_its_owner_from_a_code(signin, fake_redis):
    for n in range(signin_limit.CODE_SENDS_PER_HOUR):
        await _next_window(fake_redis, "minute")
        assert _start(signin.client(f"198.51.100.{n}")).status_code == 200
    owner = signin.client("192.0.2.1")
    await _next_window(fake_redis, "minute")
    assert _start(owner).json() == {"sent": False}
    assert len(signin.mail.sent) == signin_limit.CODE_SENDS_PER_HOUR
    # The code those starts sent works for the owner, and once it is gone (used here, or
    # expired) the next start sends one.
    assert _redeem(owner, signin.mail.code()).status_code == 200
    await _next_window(fake_redis, "minute")
    assert _start(owner).json() == {"sent": True}
    assert len(signin.mail.sent) == signin_limit.CODE_SENDS_PER_HOUR + 1
    assert _redeem(owner, signin.mail.code()).status_code == 200


# A code only staged (its email failed, and dropping it failed too) is in no inbox: past the
# hour it must not be pointed at as the code to use.
async def test_a_code_never_sent_is_not_the_one_to_use(signin, fake_redis):
    hour = signin_limit._address_budgets(_SETTINGS, _ADDRESS)[1][0]
    await fake_redis.set(hour, signin_limit.CODE_SENDS_PER_HOUR)
    await email_code_store.stage(fake_redis, _SETTINGS, _ADDRESS, "111111", None)
    assert _start(signin.client()).json() == {"sent": True}
    assert _redeem(signin.client(), signin.mail.code()).status_code == 200


# A refused start counted the address's minute: Continue again answered 200 "code" with none
# sent (review of #3199). It is refused again.
async def test_a_start_refused_for_the_day_is_refused_again(signin, fake_redis):
    client = signin.client()
    for _ in range(signin_limit.CODE_WRONG_TRIES_PER_DAY):
        await signin_limit.note_wrong_code(fake_redis, _SETTINGS, _ADDRESS)
    assert _start(client).status_code == 429
    assert _start(client).status_code == 429
    assert signin.mail.sent == []


def test_a_refused_address_is_refused_again(signin):
    client = signin.client()
    signin.mail.outcome = EmailOutcome.REJECTED
    assert _start(client, email="nobody@example.com").status_code == 422
    assert _start(client, email="nobody@example.com").status_code == 422


async def test_an_address_past_its_days_wrong_codes_is_sent_no_new_code(signin, fake_redis):
    from app.modules.account import signin_limit

    client = signin.client()
    _start(client)
    code = signin.mail.code()
    for _ in range(signin_limit.CODE_WRONG_TRIES_PER_DAY - 1):
        await signin_limit.note_wrong_code(fake_redis, _SETTINGS, _ADDRESS)
    assert _redeem(client, _wrong(code)).json()["detail"]["code"] == "email_code_wrong"
    await _next_hour(fake_redis)
    refused = _start(client)
    assert refused.status_code == 429
    # Worded as "later", with the day's own wait: "a minute" sent its user back every minute
    # to be refused again (review of #3199).
    assert refused.json()["detail"]["code"] == "email_code_limited"
    assert 60 * 60 < int(refused.headers["Retry-After"]) <= 24 * 60 * 60
    # The code already sent still signs in.
    assert _redeem(client, code).status_code == 200


# One IPv6 host holds its whole /64: each address in it was an IP of its own (review of #3199).
def test_an_ipv6_64_is_one_ip(signin):
    for n in range(30):
        assert (
            _start(signin.client(f"2001:db8::{n + 1:x}"), email=f"n{n}@example.com").status_code
            == 200
        )
    assert _start(signin.client("2001:db8::ffff:1"), email="n30@example.com").status_code == 429
    assert _start(signin.client("2001:db9::1"), email="n31@example.com").status_code == 200


# Random addresses from many IPs mailed "no account uses this address" without end (review of
# #3199): past the hourly cap nothing is sent, and the answer is the same.
async def test_no_account_emails_stop_at_their_hourly_cap(signin, fake_redis):
    from app.modules.account import signin_limit

    await fake_redis.set("rate:auth:email_code:no_account", signin_limit.NO_ACCOUNT_EMAILS_PER_HOUR)
    client = signin.client()
    assert _start(client, email="nobody@example.com").json() == {"sent": True}
    assert signin.mail.sent == []
    assert (
        _redeem(client, "999999", email="nobody@example.com").json()["detail"]["code"]
        == "email_code_wrong"
    )
    assert _start(client).status_code == 200
    assert len(signin.mail.sent) == 1


async def _past_no_account_cap(fake_redis: Any) -> None:
    await fake_redis.set("rate:auth:email_code:no_account", signin_limit.NO_ACCOUNT_EMAILS_PER_HOUR)


# Past the cap a no-account start answered 200 at once, while a start for an account waited on
# the provider and answered 503 when it was down (review of #3199): it answers as a send would.
async def test_past_the_no_account_cap_a_start_fails_as_sends_do(signin, fake_redis):
    await _past_no_account_cap(fake_redis)
    client = signin.client()
    signin.mail.outcome = EmailOutcome.RETRY
    assert _start(client).json()["detail"]["code"] == "email_code_unsent"
    unsent = _start(client, email="nobody@example.com")
    assert unsent.status_code == 503
    assert unsent.json()["detail"]["code"] == "email_code_unsent"


async def test_past_the_no_account_cap_a_start_waits_as_sends_take(fake_redis):
    for seconds in (0.9, 1.0, 1.1):
        await email_code_pace.note(fake_redis, seconds, EmailResult(EmailOutcome.SENT))
    waits: list[float] = []

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    with patch("asyncio.sleep", wait):
        result = await email_code_pace.stand_in(fake_redis, _SETTINGS)
    assert result.outcome is EmailOutcome.SENT
    assert len(waits) == 1
    assert 0.8 <= waits[0] <= 1.25


# A provider timing out took 15 s for an account and 0.4 s for the stand-in: the timing told
# which addresses had accounts (review of #3199). A failing provider is paced by its failure.
async def test_past_the_no_account_cap_a_failing_provider_is_waited_out_as_it_fails(fake_redis):
    await email_code_pace.note(fake_redis, 0.4, EmailResult(EmailOutcome.SENT))
    await email_code_pace.note(fake_redis, 12.0, EmailResult(EmailOutcome.RETRY))
    email_code_pace.forget()  # A second machine has no local samples.
    waits: list[float] = []

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    with patch("asyncio.sleep", wait):
        result = await email_code_pace.stand_in(fake_redis, _SETTINGS)
    assert result.outcome is EmailOutcome.RETRY
    assert 12.0 * 0.8 <= waits[0] <= email_code_pace.email_gateway.RESEND_TIMEOUT_SECONDS


# With the provider's answers lost, an account's start kept its hour spent while a no-account
# start's was given back, so the starts left told them apart (review of #3199). The stand-in fails
# as the last send did, lost answer and all.
async def test_past_the_no_account_cap_a_lost_answer_is_answered_as_sends_are(signin, fake_redis):
    await _past_no_account_cap(fake_redis)
    signin.mail.outcome, signin.mail.answer_lost = EmailOutcome.RETRY, True
    client = signin.client()
    with patch("asyncio.sleep", AsyncMock()):
        for email in (_ADDRESS, "nobody@example.com"):
            assert [_start(client, email=email).status_code for _ in range(2)] == [503, 503]
    hours = [key async for key in fake_redis.scan_iter("rate:auth:signin:email:*:send:hour")]
    assert sorted([int(await fake_redis.get(key)) for key in hours]) == [2, 2]


# Each machine kept its own record: one that had seen no failure answered a no-account start 200
# while another's account start failed (review of #3199). A failure is shared through Redis.
async def test_a_failure_another_machine_saw_is_answered_as_it_failed(fake_redis):
    await email_code_pace.note(fake_redis, 12.0, EmailResult(EmailOutcome.RETRY))
    email_code_pace.forget()  # This machine saw nothing.
    with patch("asyncio.sleep", AsyncMock()):
        result = await email_code_pace.stand_in(fake_redis, _SETTINGS)
    assert result.outcome is EmailOutcome.RETRY


async def test_past_the_no_account_cap_email_off_answers_as_a_send(fake_redis):
    off = Settings(jwt_secret=_SECRET, email_enabled=False)
    assert (await email_code_pace.stand_in(fake_redis, off)).outcome is EmailOutcome.SKIPPED


# The code step's own limits: ten tries a minute for one address (review of #3199).
def test_an_address_gets_ten_code_tries_a_minute(signin):
    client = signin.client()
    for _ in range(10):
        assert _redeem(client, "123456").status_code == 401
    refused = _redeem(client, "123456")
    assert refused.status_code == 429
    assert refused.json()["detail"]["code"] == "sign_in_rate_limited"


def _failing(fake_redis: Any, *, command: str = "", watch: bool = False) -> Any:
    """``fake_redis.pipeline`` whose transactions holding ``command``, or whose WATCH, fail as
    a lost connection does; the rate limits' own pipelines still run."""
    real = fake_redis.pipeline

    def pipeline(*args: Any, **kwargs: Any) -> Any:
        pipe = real(*args, **kwargs)
        execute, watched = pipe.execute, pipe.watch

        async def failing_execute(*a: Any, **k: Any) -> Any:
            if any(str(args_[0]).upper() == command for args_, _ in pipe.command_stack):
                raise redis_exc.ConnectionError()
            return await execute(*a, **k)

        async def failing_watch(*a: Any) -> Any:
            if watch:
                raise redis_exc.ConnectionError()
            return await watched(*a)

        pipe.execute, pipe.watch = failing_execute, failing_watch
        return pipe

    return patch.object(fake_redis, "pipeline", pipeline)


def test_redis_down_answers_503(signin, fake_redis):
    with _failing(fake_redis, command="HSET"):
        response = _start(signin.client())
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "sign_in_unavailable"


def test_a_redis_error_while_checking_answers_503(signin, fake_redis):
    with _failing(fake_redis, watch=True):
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


# Every lookup test fakes the query: an exact match in its place would pass them all, and an
# account stored as "Maya@Example.com" would get the no-account email (review of #3199).
async def test_the_lookup_matches_the_address_whatever_its_case():
    from sqlalchemy.dialects import postgresql

    session = fake_session()
    session.execute.return_value = _rows()
    await users_repo.get_by_address(session, _ADDRESS)
    statement = session.execute.call_args.args[0]
    where = str(statement.whereclause.compile(dialect=postgresql.dialect()))
    assert where.startswith("lower(users.email) = ")


# ── the copy ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("locale", ["en", "es", "fr", "pt", "ru", "tr", "am", "hi"])
def test_every_app_language_has_its_own_emails(locale):
    subject, html, text = email_code_copy.code_email("042817", locale)
    assert "042817" in subject and "042817" in html and "042817" in text
    no_subject, no_html, no_text = email_code_copy.no_account_email(locale)
    assert _names_apple_account_page(no_text) and _names_apple_account_page(no_html)
    if locale != "en":
        assert subject != email_code_copy.code_email("042817", "en")[0]
        assert no_subject != email_code_copy.no_account_email("en")[0]


def test_an_unknown_language_gets_english():
    assert email_code_copy.code_email("1", "xx")[0] == email_code_copy.code_email("1", "en")[0]


@pytest.mark.parametrize("lost", [False, True])
async def test_previous_code_expires_while_replacement_is_in_flight(signin, fake_redis, lost):
    client = signin.client()
    _start(client)
    await _next_window(fake_redis, "minute")

    async def expire_previous(_code):
        await fake_redis.expire(email_code_store.code_key(_SETTINGS, _ADDRESS), 0)

    signin.mail.in_flight = expire_previous
    if lost:
        signin.mail.outcome, signin.mail.answer_lost = EmailOutcome.RETRY, True
    assert _start(client).status_code == (503 if lost else 200)
    assert _redeem(client, signin.mail.code()).status_code == 200


async def test_a_failed_resend_cannot_transfer_an_old_code_to_a_new_account(signin, fake_redis):
    client = signin.client()
    _start(client)
    old = signin.mail.code()
    await _next_window(fake_redis, "minute")
    signin.accounts[_ADDRESS] = make_user(email=_ADDRESS)
    signin.mail.outcome = EmailOutcome.RETRY
    assert _start(client).status_code == 503
    assert _redeem(client, old).json()["detail"]["code"] == "email_code_expired"


async def test_expired_send_windows_are_not_recreated_by_refunds(fake_redis):
    await signin_limit.code_send_refund(fake_redis, _SETTINGS, _ADDRESS)
    for key, _, _ in signin_limit._address_budgets(_SETTINGS, _ADDRESS):
        assert await fake_redis.get(key) is None


async def test_three_case_variants_prioritize_exact_address_before_the_limit():
    from sqlalchemy import create_engine

    from app.repositories.users import User

    session = fake_session()
    rows = [
        make_user(email=address) for address in ("Maya@Example.com", "MAYA@example.com", _ADDRESS)
    ]
    with create_engine("sqlite://").connect() as db:
        db.exec_driver_sql("CREATE TABLE users (email TEXT)")
        for row in rows:
            db.exec_driver_sql("INSERT INTO users VALUES (?)", (row.email,))

        def execute(statement):
            emails = list(db.execute(statement.with_only_columns(User.email)).scalars())
            assert len(emails) == 2
            return _rows(*(row for row in rows if row.email in emails))

        session.execute.side_effect = execute
        assert await users_repo.get_by_address(session, _ADDRESS) is rows[-1]


# A flood of tries at one address lost every round: the try answers wrong, checking nothing,
# and is no wrong code of the address's (it was never compared).
async def test_a_try_that_loses_every_round_answers_wrong(fake_redis):
    from app.core.redis_watch import WatchContendedError

    with (
        patch.object(email_code_store, "try_code", AsyncMock(side_effect=WatchContendedError())),
        pytest.raises(AuthenticationError) as wrong,
    ):
        await _redeem_now(fake_redis, "042817")
    assert wrong.value.code == "email_code_wrong"
    assert [key async for key in fake_redis.scan_iter("*wrong*")] == []


# Two sends in a row lost their answers: keeping the second overwrote the first, which failed if
# only its email arrived (review of #3199). Every possibly delivered code is kept.
@pytest.mark.parametrize("arrived", [0, 1])
def test_consecutive_lost_answers_keep_every_code(signin, arrived):
    client = signin.client()
    signin.mail.outcome, signin.mail.answer_lost = EmailOutcome.RETRY, True
    codes = []
    for _ in range(2):
        assert _start(client).status_code == 503
        codes.append(signin.mail.code())
    assert _redeem(client, codes[arrived]).status_code == 200
    # Used once: the right code used them all up.
    assert _redeem(client, codes[1 - arrived]).json()["detail"]["code"] == "email_code_expired"


def test_a_failed_resend_preserves_a_possibly_delivered_first_code(signin):
    client = signin.client()
    signin.mail.outcome, signin.mail.answer_lost = EmailOutcome.RETRY, True
    assert _start(client).status_code == 503
    first = signin.mail.code()
    signin.mail.answer_lost = False
    assert _start(client).status_code == 503
    assert _redeem(client, first).status_code == 200
    assert _redeem(client, first).json()["detail"]["code"] == "email_code_expired"


async def test_gmail_aliases_share_delivery_limits_only(fake_redis):
    a, b = "ma.ya+1@gmail.com", "maya+2@googlemail.com"
    assert signin_limit._address_budgets(_SETTINGS, a) == signin_limit._address_budgets(
        _SETTINGS, b
    )
    assert email_code_store.code_key(_SETTINGS, a) != email_code_store.code_key(_SETTINGS, b)
    for _ in range(signin_limit.CODE_SENDS_PER_HOUR):
        assert await signin_limit.no_account_email_allowed(fake_redis, _SETTINGS, a)
    assert not await signin_limit.no_account_email_allowed(fake_redis, _SETTINGS, b)


async def test_overlap_does_not_keep_a_failed_send_reserved(fake_redis):
    from starlette.requests import Request

    request = Request({"type": "http", "client": ("127.0.0.1", 443), "headers": []})
    args = (fake_redis, request, _SETTINGS, _ADDRESS)
    assert (await signin_limit.code_send_allowed(*args)).verdict == "send"
    assert (await signin_limit.code_send_allowed(*args)).verdict == "recent"
    await signin_limit.code_send_refund(fake_redis, _SETTINGS, _ADDRESS)
    assert (await signin_limit.code_send_allowed(*args)).verdict == "send"
