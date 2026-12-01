"""Fact pairs the merge judged two things, so consolidation leaves them and stops asking.

"User is allergic to peanuts and carries an EpiPen" and the same with shellfish read
alike word for word; the merge model says they are two facts, both stay, and without a
record every Memory visit queued the job to ask again. Best effort: Redis down reads as
none recorded, and the worst case is one more question.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from uuid import UUID

from redis.asyncio import Redis

from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)

# Long enough that a pair is asked about a few times a year at most; a fact edited since
# is another pair (``consolidation.pair_key``).
_TTL_SECONDS = 60 * 60 * 24 * 90


def _key(user_id: UUID) -> str:
    return f"memconsolidate:distinct:{user_id}"


async def read(user_id: UUID, redis: Redis | None = None) -> frozenset[str]:
    """The pair keys judged two things for this user; none when Redis can't say."""
    try:
        members = await (redis or get_redis_client()).smembers(_key(user_id))
    except Exception:
        logger.debug("distinct memory pairs read failed user_id=%s", user_id, exc_info=True)
        return frozenset()
    return frozenset(m.decode() if isinstance(m, bytes) else str(m) for m in members)


async def remember(user_id: UUID, keys: Iterable[str]) -> None:
    """Record pair keys judged two things."""
    keys = list(keys)
    if not keys:
        return
    try:
        async with get_redis_client().pipeline(transaction=True) as pipe:
            pipe.sadd(_key(user_id), *keys)
            pipe.expire(_key(user_id), _TTL_SECONDS)
            await pipe.execute()
    except Exception:
        logger.debug("distinct memory pairs write failed user_id=%s", user_id, exc_info=True)
