"""The accounts deleted lately, kept outside the database, so a restore deletes them again.

A database backup (Neon's snapshots, the daily copy outside Neon) is up to 35 days old. A
restore from one brings back every account deleted after it was taken: the privacy pages
promise it never does. The worker's sweep records each deleted account's id here, in Redis
(another provider, which a database restore leaves alone), for as long as the oldest
backup is kept; after a restore, ``python -m app.modules.account.replay_deletions`` deletes
again every account recorded since the copy was taken (docs/ROLLBACK.md).

One sorted set, member the user id and score the time it was deleted: an add and the
trim of what has aged out are logarithmic, and the set holds 35 days of deletions.
"""

from __future__ import annotations

from uuid import UUID

from redis.asyncio import Redis

LEDGER_KEY = "recall:account:deleted"
# The longest any database backup is kept (Neon's weekly snapshot, 35 days).
KEEP_SECONDS = 35 * 24 * 60 * 60


async def record_deleted(redis: Redis, user_id: UUID, *, now: float) -> None:
    """Note the account as deleted at *now*; a retried sweep keeps the first time."""
    async with redis.pipeline(transaction=False) as pipe:
        pipe.zadd(LEDGER_KEY, {str(user_id): now}, nx=True)
        pipe.zremrangebyscore(LEDGER_KEY, "-inf", now - KEEP_SECONDS)
        await pipe.execute()


async def deleted_since(redis: Redis, since: float) -> list[UUID]:
    """Every account deleted at or after *since*, oldest first."""
    raw = await redis.zrangebyscore(LEDGER_KEY, since, "+inf")
    return [UUID(item.decode() if isinstance(item, bytes) else str(item)) for item in raw]
