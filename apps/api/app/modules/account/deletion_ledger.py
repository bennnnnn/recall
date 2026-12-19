"""The accounts deleted lately, kept outside the database, so a restore deletes them again.

A database backup (Neon's snapshots, the daily copy outside Neon) is up to 35 days old. A
restore from one brings back every account deleted after it was taken: the privacy pages
promise it never does. The delete records each deleted account's id here as soon as it
commits (and its sweep again, should Redis have failed then), in Redis (another provider,
which a database restore leaves alone), for as long as the oldest backup is kept. After a
restore, before the app reopens, ``python -m app.modules.account.replay_deletions`` deletes
again every account recorded since the copy was taken (docs/ROLLBACK.md).

One sorted set, member the user id and score the time it was deleted: an add and the
trim of what has aged out are logarithmic. The worker's hourly retention cycle trims it
(``drop_expired``), so it holds 35 days of deletions and no record outlives them.
"""

from __future__ import annotations

from uuid import UUID

from redis.asyncio import Redis

LEDGER_KEY = "recall:account:deleted"
# The longest any database backup is kept (Neon's weekly snapshot, 35 days).
KEEP_SECONDS = 35 * 24 * 60 * 60


async def record_deleted(redis: Redis, user_id: UUID, *, now: float) -> None:
    """Note the account as deleted at *now*; a second note (the sweep's) keeps the first."""
    await redis.zadd(LEDGER_KEY, {str(user_id): now}, nx=True)


async def drop_expired(redis: Redis, *, now: float) -> int:
    """Drop the records older than every backup; the worker's hourly retention cycle runs
    it, so a record never outlives its 35 days waiting for the next deletion."""
    return int(await redis.zremrangebyscore(LEDGER_KEY, "-inf", now - KEEP_SECONDS) or 0)


async def deleted_since(redis: Redis, since: float) -> list[UUID]:
    """Every account deleted at or after *since*, oldest first."""
    raw = await redis.zrangebyscore(LEDGER_KEY, since, "+inf")
    return [UUID(item.decode() if isinstance(item, bytes) else str(item)) for item in raw]
