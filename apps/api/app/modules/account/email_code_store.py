"""The sign-in code's Redis hash (``email_code.py``): its key and digests, and a code staged
beside the one already sent while its email goes out.

The hash holds ``digest`` (the code sent), ``user`` and ``tries``; a code being sent waits in
``next`` with its own ``next_tries`` and becomes the code only once its email went out
(``keep``), so a resend that fails leaves the sent code working (``unstage``), and one whose
answer was lost leaves both working (``hold_staged``).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from uuid import UUID

from redis import exceptions as redis_exc
from redis.asyncio import Redis
from redis.typing import EncodableT, FieldT

from app.core.config import Settings
from app.exceptions import RedisUnavailableError

logger = logging.getLogger(__name__)

CODE_TTL_SECONDS = 10 * 60
# Tries at the same code at once each read it again after a lost transaction; past this many
# rounds (a flood at one address) the try answers wrong, checking nothing.
WATCH_ROUNDS = 8


def _hmac(settings: Settings, text: str) -> str:
    return hmac.new(settings.jwt_secret.encode(), text.encode(), hashlib.sha256).hexdigest()


def code_key(settings: Settings, address: str) -> str:
    """The code's hash (digest, account, tries): an HMAC of the address, never the address."""
    return f"auth:email_code:{_hmac(settings, f'email-code-key:{address}')[:32]}"


def code_digest(settings: Settings, address: str, code: str) -> str:
    """Bound to the address: a code sent to one address checks for no other."""
    return _hmac(settings, f"email-code:{address}:{code}")


def as_text(value: object) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


async def stage(
    redis: Redis, settings: Settings, address: str, code: str, user_id: UUID | None
) -> None:
    """Holds ``code`` beside the code already sent (``next``), before its email goes out; the
    tries and the sent code are left as they are. Raises ``RedisUnavailableError``: no email
    is sent for a code the store could not take."""
    key = code_key(settings, address)
    fields: dict[FieldT, EncodableT] = {
        "next": code_digest(settings, address, code),
        "user": "" if user_id is None else str(user_id),
        # The wrong tries made while it is staged: they stay its own once it is kept.
        "next_tries": "0",
    }
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.hset(key, mapping=fields)
            # A new hash lives a code's life; one holding a sent code keeps that code's.
            pipe.expire(key, CODE_TTL_SECONDS, nx=True)
            await pipe.execute()
    except redis_exc.RedisError as exc:
        raise RedisUnavailableError("email code store unavailable") from exc


async def unstage(redis: Redis, settings: Settings, address: str) -> None:
    """Drops a staged code whose email was not sent, and the hash with it when no sent code is
    there. Best effort: one left behind is in no inbox, and expires with the hash."""
    key = code_key(settings, address)
    try:
        async with redis.pipeline(transaction=True) as pipe:
            await pipe.watch(key)
            sent = await pipe.hexists(key, "digest")
            pipe.multi()
            if sent:
                pipe.hdel(key, "next", "next_tries")
            else:
                pipe.delete(key)
            await pipe.execute()
    except redis_exc.RedisError:
        logger.warning("Could not drop an unsent sign-in code; it expires with its hash")


async def hold_staged(redis: Redis, settings: Settings, address: str) -> None:
    """Keeps a staged code whose email may have gone out for a code's life, beside the code
    already sent. Best effort: it otherwise ends with the hash."""
    try:
        await redis.expire(code_key(settings, address), CODE_TTL_SECONDS)
    except redis_exc.RedisError:
        logger.warning("Could not hold a sign-in code that may have been sent")


async def keep(
    redis: Redis, settings: Settings, address: str, code: str, user_id: UUID | None
) -> None:
    """Makes the staged ``code``, now sent, the address's code: the last one ends, and the
    tries are the ones made against it while it was staged. Only while it is still staged: a
    code used, or ended by its tries, while its email was out never comes back (review of
    #3199). Best effort: if the store fails here, the staged code still signs in."""
    key = code_key(settings, address)
    digest = code_digest(settings, address, code)
    try:
        async with redis.pipeline(transaction=True) as pipe:
            for _ in range(WATCH_ROUNDS):
                try:
                    await pipe.watch(key)
                    stored = {as_text(k): as_text(v) for k, v in (await pipe.hgetall(key)).items()}
                    if stored.get("next") != digest:
                        await pipe.reset()
                        return
                    fields: dict[FieldT, EncodableT] = {
                        "digest": digest,
                        "user": "" if user_id is None else str(user_id),
                        "tries": stored.get("next_tries", "0"),
                    }
                    # One transaction: a new code replaces the last and its tries together.
                    pipe.multi()
                    pipe.delete(key)
                    pipe.hset(key, mapping=fields)
                    pipe.expire(key, CODE_TTL_SECONDS)
                    await pipe.execute()
                    return
                except redis_exc.WatchError:
                    continue
    except redis_exc.RedisError:
        logger.warning("Could not keep a sent sign-in code; its staged copy still signs in")
