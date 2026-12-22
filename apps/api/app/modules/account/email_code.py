"""Sign-in by a code sent to the account's email: the way back in on a phone without the
account's Google or Apple sign-in (an Apple account on Android, a lost phone; owner,
2026-12-22).

* **Only an existing account.** A code signs in to the account that holds the address and
  makes none: an account per address would let one inbox (``a+1@``, ``a+2@``, …) make as
  many Free accounts as it likes. An address with no account gets an email saying so, with
  how to sign up and where Apple's Hide My Email address is found. Neither step tells
  whether an address has an account: the start answers the same either way, and the address
  with none keeps a code too, one never sent, so its tries answer wrong, then expired, as an
  account's do.
* **The code.** Six digits from ``secrets``, kept only as an HMAC (the JWT secret) of the
  address and the code, in one hash with the account's id and the tries, under an HMAC of
  the address, for ``email_code_store.CODE_TTL_SECONDS``. A new code replaces the last once
  its email is sent (a resend that fails leaves the code already sent working; one whose
  answer was lost leaves both; ``email_code_store.py``). ``MAX_TRIES`` wrong
  tries end it, and a right one is used once. Each try is one WATCH transaction on all live hashes:
  tries sent at once are each counted before any is compared, and a try that overlapped a
  new code is read again against it, so a right old code never spends the new one.
* **Sending** is limited per IP and per address before anything is read
  (``signin_limit.code_send_allowed``), and the code is checked under the sign-in limits.
* **The store-review address** (``review_login.py``) gets no code: the start answers
  ``password`` (``asks_password``, before any send is counted), and the phone asks the
  review password (``POST /auth/email``).

Redis down fails closed (``RedisUnavailableError``, answered 503 ``sign_in_unavailable``).
"""

from __future__ import annotations

import hmac
import logging
import secrets
import time
from typing import Literal
from uuid import UUID

from redis import exceptions as redis_exc
from redis.asyncio import Redis
from redis.asyncio.client import Pipeline
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.exceptions import AuthenticationError, DomainError, RedisUnavailableError
from app.gateways import email_gateway
from app.models.orm import User
from app.modules.account import email_code_pace, email_code_store, review_login, signin_limit
from app.modules.account.email_code_copy import code_email, no_account_email
from app.repositories import users as users_repo

logger = logging.getLogger(__name__)

CODE_DIGITS = 6
MAX_TRIES = 5

StartNext = Literal["code", "password"]


class CodeNotSentError(DomainError):
    """The email could not be sent: 503 ``email_code_unsent`` (the provider down, or this
    server has no way to send email). Nothing was kept (unless the email may have gone out,
    ``CodeMaybeSentError``): a code sent before still works, and the next start sends a new
    one."""

    status_code = 503
    default_code = "email_code_unsent"


class CodeMaybeSentError(CodeNotSentError):
    """The provider's answer was lost after the email went out: answered as unsent, and its
    code kept, which signs in if the email arrives (review of #3199)."""


class AddressRefusedError(DomainError):
    """The provider refused the address for good: 422 ``email_code_undeliverable``. An
    address with no account is mailed too, so the answer tells nothing about accounts."""

    status_code = 422
    default_code = "email_code_undeliverable"


def wrong_code() -> AuthenticationError:
    return AuthenticationError("That code isn't right", code="email_code_wrong")


def expired_code() -> AuthenticationError:
    """No code to check: it expired, was used, was tried ``MAX_TRIES`` times, or none was sent."""
    return AuthenticationError("That code has expired", code="email_code_expired")


def normal_address(email: str) -> str:
    return email.strip().lower()


def _new_code() -> str:
    return f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"


def asks_password(settings: Settings, email: str) -> bool:
    """The store-review address: asked its password, never sent a code."""
    return review_login.is_review_address(settings, email)


async def start(
    session: AsyncSession, redis: Redis, settings: Settings, email: str, locale: str | None
) -> StartNext:
    """Send a code to the account at ``email``, or the no-account email (keeping a code that
    is never sent); the phone asks the code next. Raises ``CodeNotSentError`` or
    ``AddressRefusedError`` for a send that failed. The review address is the caller's to
    answer first (``asks_password``)."""
    address = normal_address(email)
    user = await users_repo.get_by_address(session, address)
    # What the email needs, read before the read ends: no connection waits on the provider.
    account = None if user is None else (user.id, user.email, user.locale or locale)
    await session.rollback()
    code = _new_code()
    # Staged before the email, beside the code already sent: an emailed code is always one the
    # store holds, and a failed send leaves the code in the inbox working (review of #3199).
    user_id = None if account is None else account[0]
    await email_code_store.stage(redis, settings, address, code, user_id)
    if account is None:
        if await signin_limit.no_account_email_allowed(redis):
            sent = await _send(redis, settings, address, *no_account_email(locale))
        else:
            # Answered as a send: as slow, and failing as sends do now (``email_code_pace``).
            logger.warning("No-account sign-in emails past their hourly cap; none sent")
            sent = await email_code_pace.stand_in(redis, settings)
    else:
        _, to, language = account
        sent = await _send(redis, settings, to, *code_email(code, language))
    try:
        _require_sent(sent)
    except CodeMaybeSentError:
        # Keep the possibly delivered code out of the next send's staging slot.
        await email_code_store.finish(redis, settings, address, code, user_id, sent=None)
        raise
    except DomainError:
        await email_code_store.finish(redis, settings, address, code, user_id, sent=False)
        raise
    await email_code_store.finish(redis, settings, address, code, user_id, sent=True)
    return "code"


async def _send(
    redis: Redis, settings: Settings, to: str, subject: str, html: str, text: str
) -> email_gateway.EmailResult:
    began = time.monotonic()
    result = await email_gateway.deliver_email(
        settings, to=to, subject=subject, html=html, text=text
    )
    if result.outcome is not email_gateway.EmailOutcome.REJECTED:
        # A refused address says nothing of the provider; every other answer does.
        await email_code_pace.note(redis, time.monotonic() - began, result)
    return result


async def has_live_code(redis: Redis, settings: Settings, address: str) -> bool:
    """A code for ``address`` (lower case) is kept and not yet used or expired: sent to an
    account's inbox, or the no-account start's code that is never sent. A code only staged
    (its email not yet sent, or never) is not one."""
    try:
        return bool(await redis.hexists(email_code_store.code_key(settings, address), "digest"))
    except redis_exc.RedisError as exc:
        raise RedisUnavailableError("email code store unavailable") from exc


async def redeem(
    session: AsyncSession, redis: Redis, settings: Settings, email: str, code: str
) -> User:
    """The account the code at ``email`` signs in to. Raises ``wrong_code()`` or
    ``expired_code()``; a right code is used up."""
    address = normal_address(email)
    key = email_code_store.code_key(settings, address)
    digest = email_code_store.code_digest(settings, address, code.strip())
    try:
        async with redis.pipeline(transaction=True) as pipe:
            for _ in range(email_code_store.WATCH_ROUNDS):
                try:
                    user_id = await _try_code(pipe, key, digest)
                    break
                except redis_exc.WatchError:
                    continue
            else:
                raise wrong_code()
    except redis_exc.RedisError as exc:
        raise RedisUnavailableError("email code store unavailable") from exc
    except _WrongCode as wrong:
        # Counted toward the address's wrong codes a day (``signin_limit``).
        await signin_limit.note_wrong_code(redis, settings, address)
        raise expired_code() if wrong.ended else wrong_code() from None
    if not user_id:
        # The code kept for an address with no account: nothing to sign in to.
        raise expired_code()
    user = await users_repo.get_by_id(session, UUID(user_id))
    # Deleted, or its address changed (a later Google sign-in) since the code was sent.
    if user is None or normal_address(user.email) != address:
        raise expired_code()
    return user


async def _try_code(pipe: Pipeline, key: str, digest: str) -> str:
    """One try at the code in ``key``, as one transaction: the account id ("" for an address
    with none) for a right code, which it uses up. Raises ``WatchError`` when the hash
    changed under it (another try, a new code), for the caller to read it again."""
    keys = (key, email_code_store.uncertain_key(key), email_code_store.staged_key(key))
    await pipe.watch(*keys)
    records = []
    for candidate in keys:
        fields = {
            email_code_store.as_text(k): email_code_store.as_text(v)
            for k, v in (await pipe.hgetall(candidate)).items()
        }
        if "digest" in fields:
            records.append((candidate, fields))
    if not records:
        raise expired_code()
    match = next((row for _, row in records if hmac.compare_digest(row["digest"], digest)), None)
    ended = any(int(row["tries"]) + 1 >= MAX_TRIES for _, row in records)
    pipe.multi()
    if match is not None or ended:
        pipe.delete(*keys)
    else:
        for candidate, _ in records:
            pipe.hincrby(candidate, "tries", 1)
    await pipe.execute()
    if match is not None:
        return match["user"]
    raise _WrongCode(ended=ended)


class _WrongCode(Exception):
    def __init__(self, *, ended: bool) -> None:
        super().__init__("wrong code")
        self.ended = ended


def _require_sent(result: email_gateway.EmailResult) -> None:
    if result.outcome is email_gateway.EmailOutcome.REJECTED:
        raise AddressRefusedError("This email address can't receive mail")
    if result.maybe_delivered:
        raise CodeMaybeSentError("The sign-in email may not have been sent")
    if not result.sent:
        raise CodeNotSentError("The sign-in email could not be sent")
