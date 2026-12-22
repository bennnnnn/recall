"""One expiring hash per sign-in code. While a replacement is in flight, its
account, attempts and expiry are independent of the code already in the inbox.
Redemption watches both records and consumes them together.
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


def staged_key(key: str) -> str:
    return key + ":next"


def uncertain_key(key: str) -> str:
    """The last unconfirmed delivery, independent of a subsequent in-flight send."""
    return key + ":uncertain"


async def stage(
    redis: Redis, settings: Settings, address: str, code: str, user_id: UUID | None
) -> None:
    """Store the replacement before sending, without extending the previous code."""
    key = staged_key(code_key(settings, address))
    fields: dict[FieldT, EncodableT] = {
        "digest": code_digest(settings, address, code),
        "user": "" if user_id is None else str(user_id),
        "tries": 0,
    }
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.hset(key, mapping=fields)
            pipe.expire(key, CODE_TTL_SECONDS)
            await pipe.execute()
    except redis_exc.RedisError as exc:
        raise RedisUnavailableError("email code store unavailable") from exc


async def finish(
    redis: Redis,
    settings: Settings,
    address: str,
    code: str,
    user_id: UUID | None,
    *,
    sent: bool | None,
) -> None:
    """Promote or discard only this send. Never recreate a consumed code or reset tries.
    None keeps a possibly delivered code beside the last confirmed one, with its own expiry."""
    key = code_key(settings, address)
    staged = staged_key(key)
    digest = code_digest(settings, address, code)
    owner = "" if user_id is None else str(user_id)
    try:
        async with redis.pipeline(transaction=True) as pipe:
            for _ in range(WATCH_ROUNDS):
                try:
                    await pipe.watch(staged)
                    stored = {
                        as_text(k): as_text(v) for k, v in (await pipe.hgetall(staged)).items()
                    }
                    if stored.get("digest") != digest or stored.get("user") != owner:
                        return
                    pipe.multi()
                    if sent is None:
                        pipe.rename(staged, uncertain_key(key))
                    elif sent:
                        pipe.rename(staged, key)
                        pipe.expire(key, CODE_TTL_SECONDS)
                        pipe.delete(uncertain_key(key))
                    else:
                        pipe.delete(staged)
                    await pipe.execute()
                    return
                except redis_exc.WatchError:
                    continue
    except redis_exc.RedisError:
        logger.warning("Could not finalize a sign-in code. Its staged copy expires automatically.")
