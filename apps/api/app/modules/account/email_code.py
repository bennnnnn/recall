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
  the address, for ``CODE_TTL_SECONDS``. A new code replaces the last. ``MAX_TRIES`` wrong
  tries end it, and a right one is used once. Each try is one WATCH transaction on the hash:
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

import hashlib
import hmac
import logging
import secrets
from typing import Literal
from uuid import UUID

from redis import exceptions as redis_exc
from redis.asyncio import Redis
from redis.asyncio.client import Pipeline
from redis.typing import EncodableT, FieldT
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.exceptions import AuthenticationError, DomainError, RedisUnavailableError
from app.gateways import email_gateway
from app.models.orm import User
from app.modules.account import review_login
from app.modules.account.email_code_copy import code_email, no_account_email
from app.repositories import users as users_repo

logger = logging.getLogger(__name__)

CODE_DIGITS = 6
CODE_TTL_SECONDS = 10 * 60
MAX_TRIES = 5
# Tries at the same code at once each read it again after a lost transaction; past this many
# rounds (a flood at one address) the try answers wrong, checking nothing.
_REDEEM_ROUNDS = 8

StartNext = Literal["code", "password"]


class CodeNotSentError(DomainError):
    """The email could not be sent: 503 ``email_code_unsent`` (the provider down, or this
    server has no way to send email). Nothing was kept, so the next start sends a new code."""

    status_code = 503
    default_code = "email_code_unsent"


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


def _hmac(settings: Settings, text: str) -> str:
    return hmac.new(settings.jwt_secret.encode(), text.encode(), hashlib.sha256).hexdigest()


def _key(settings: Settings, address: str) -> str:
    """The code's hash (digest, account, tries): an HMAC of the address, never the address."""
    return f"auth:email_code:{_hmac(settings, f'email-code-key:{address}')[:32]}"


def _code_digest(settings: Settings, address: str, code: str) -> str:
    """Bound to the address: a code sent to one address checks for no other."""
    return _hmac(settings, f"email-code:{address}:{code}")


def _new_code() -> str:
    return f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"


def _text(value: object) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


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
    code = await _keep_code(redis, settings, address, None if account is None else account[0])
    if account is None:
        subject, html, text = no_account_email(locale)
        to = address
    else:
        _, to, language = account
        subject, html, text = code_email(code, language)
    result = await email_gateway.deliver_email(
        settings, to=to, subject=subject, html=html, text=text
    )
    if not result.sent:
        # A code no one received is no code: the next start makes a new one.
        await _forget_code(redis, settings, address)
    _require_sent(result)
    return "code"


async def redeem(
    session: AsyncSession, redis: Redis, settings: Settings, email: str, code: str
) -> User:
    """The account the code at ``email`` signs in to. Raises ``wrong_code()`` or
    ``expired_code()``; a right code is used up."""
    address = normal_address(email)
    key = _key(settings, address)
    digest = _code_digest(settings, address, code.strip())
    try:
        async with redis.pipeline(transaction=True) as pipe:
            for _ in range(_REDEEM_ROUNDS):
                try:
                    user_id = await _try_code(pipe, key, digest)
                    break
                except redis_exc.WatchError:
                    continue
            else:
                raise wrong_code()
    except redis_exc.RedisError as exc:
        raise RedisUnavailableError("email code store unavailable") from exc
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
    await pipe.watch(key)
    stored = {_text(name): _text(value) for name, value in (await pipe.hgetall(key)).items()}
    if "digest" not in stored:
        raise expired_code()
    tries = int(stored.get("tries", "0")) + 1
    right = hmac.compare_digest(stored["digest"], digest)
    pipe.multi()
    if right or tries >= MAX_TRIES:
        pipe.delete(key)
    else:
        pipe.hset(key, "tries", tries)
    await pipe.execute()
    if right:
        return stored.get("user", "")
    raise expired_code() if tries >= MAX_TRIES else wrong_code()


async def _keep_code(redis: Redis, settings: Settings, address: str, user_id: UUID | None) -> str:
    code = _new_code()
    key = _key(settings, address)
    fields: dict[FieldT, EncodableT] = {
        "digest": _code_digest(settings, address, code),
        "user": "" if user_id is None else str(user_id),
        "tries": "0",
    }
    try:
        # One transaction: a new code replaces the last and its tries together.
        async with redis.pipeline(transaction=True) as pipe:
            pipe.delete(key)
            pipe.hset(key, mapping=fields)
            pipe.expire(key, CODE_TTL_SECONDS)
            await pipe.execute()
    except redis_exc.RedisError as exc:
        raise RedisUnavailableError("email code store unavailable") from exc
    return code


async def _forget_code(redis: Redis, settings: Settings, address: str) -> None:
    try:
        await redis.delete(_key(settings, address))
    except redis_exc.RedisError:
        # It expires by itself; the sign-in already answers that the email failed.
        logger.warning("Unsent email code not cleared; it expires in %ss", CODE_TTL_SECONDS)


def _require_sent(result: email_gateway.EmailResult) -> None:
    if result.outcome is email_gateway.EmailOutcome.REJECTED:
        raise AddressRefusedError("This email address can't receive mail")
    if not result.sent:
        raise CodeNotSentError("The sign-in email could not be sent")
