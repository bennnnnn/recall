"""Sign-in by a code sent to the account's email: the way back in on a phone without the
account's Google or Apple sign-in (an Apple account on Android, a lost phone; owner,
2026-12-22).

* **Only an existing account.** A code signs in to the account that holds the address and
  makes none: an account per address would let one inbox (``a+1@``, ``a+2@``, …) make as
  many Free accounts as it likes. An address with no account gets an email saying so, with
  how to sign up and where Apple's Hide My Email address is found. The start answers the
  same either way, so the form never tells whether an address has an account.
* **The code.** Six digits from ``secrets``, kept only as an HMAC (the JWT secret) of the
  address and the code, with the account's id, under an HMAC of the address, for
  ``CODE_TTL_SECONDS``. A new code replaces the last. ``MAX_TRIES`` wrong tries end it, and
  a right one is used once: the delete that ends it decides between two tries at once.
* **Sending** is limited per address and per IP before anything is read
  (``signin_limit.code_send_allowed``), and the code is checked under the sign-in limits.
* **The store-review address** (``review_login.py``) gets no code: the start answers
  ``password``, and the phone asks the review password (``POST /auth/email``).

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


def _keys(settings: Settings, address: str) -> tuple[str, str]:
    """The code's key and its tries' key: an HMAC of the address, never the address."""
    digest = _hmac(settings, f"email-code-key:{address}")[:32]
    return f"auth:email_code:{digest}", f"auth:email_code_tries:{digest}"


def _code_digest(settings: Settings, address: str, code: str) -> str:
    """Bound to the address: a code sent to one address checks for no other."""
    return _hmac(settings, f"email-code:{address}:{code}")


def _new_code() -> str:
    return f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"


def _text(value: object) -> str | None:
    if isinstance(value, bytes):
        return value.decode()
    return value if isinstance(value, str) else None


async def start(
    session: AsyncSession, redis: Redis, settings: Settings, email: str, locale: str | None
) -> StartNext:
    """Send a code to the account at ``email``, or the no-account email; say what the phone
    asks next. Raises ``CodeNotSentError`` or ``AddressRefusedError`` for a send that failed."""
    if review_login.is_review_address(settings, email):
        return "password"
    address = normal_address(email)
    user = await users_repo.get_by_address(session, address)
    # What the email needs, read before the read ends: no connection waits on the provider.
    account = None if user is None else (user.id, user.email, user.locale or locale)
    await session.rollback()
    if account is None:
        subject, html, text = no_account_email(locale)
        _require_sent(
            await email_gateway.deliver_email(
                settings, to=address, subject=subject, html=html, text=text
            )
        )
        return "code"
    user_id, to, language = account
    code = await _keep_code(redis, settings, address, user_id)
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
    code_key, tries_key = _keys(settings, address)
    try:
        stored = _text(await redis.get(code_key))
        if stored is None:
            raise expired_code()
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(tries_key)
            pipe.expire(tries_key, CODE_TTL_SECONDS)
            tries, _ = await pipe.execute()
        digest, _, user_id = stored.partition(":")
        if not hmac.compare_digest(digest, _code_digest(settings, address, code.strip())):
            if int(tries) >= MAX_TRIES:
                await redis.delete(code_key, tries_key)
                raise expired_code()
            raise wrong_code()
        # Used once: of two right tries at once, only the one whose delete took it signs in.
        if await redis.delete(code_key) != 1:
            raise expired_code()
        await redis.delete(tries_key)
    except redis_exc.RedisError as exc:
        raise RedisUnavailableError("email code store unavailable") from exc
    user = await users_repo.get_by_id(session, UUID(user_id))
    # Deleted, or its address changed (a later Google sign-in) since the code was sent.
    if user is None or normal_address(user.email) != address:
        raise expired_code()
    return user


async def _keep_code(redis: Redis, settings: Settings, address: str, user_id: UUID) -> str:
    code = _new_code()
    code_key, tries_key = _keys(settings, address)
    value = f"{_code_digest(settings, address, code)}:{user_id}"
    try:
        # The tries first: a code is never kept with an older code's tries.
        await redis.set(tries_key, 0, ex=CODE_TTL_SECONDS)
        await redis.set(code_key, value, ex=CODE_TTL_SECONDS)
    except redis_exc.RedisError as exc:
        raise RedisUnavailableError("email code store unavailable") from exc
    return code


async def _forget_code(redis: Redis, settings: Settings, address: str) -> None:
    try:
        await redis.delete(*_keys(settings, address))
    except redis_exc.RedisError:
        # It expires by itself; the sign-in already answers that the email failed.
        logger.warning("Unsent email code not cleared; it expires in %ss", CODE_TTL_SECONDS)


def _require_sent(result: email_gateway.EmailResult) -> None:
    if result.outcome is email_gateway.EmailOutcome.REJECTED:
        raise AddressRefusedError("This email address can't receive mail")
    if not result.sent:
        raise CodeNotSentError("The sign-in email could not be sent")
