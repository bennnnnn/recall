"""One optimistic Redis transaction, read again when another write lands under its watch.

Each caller wrote its own ``for _ in range(8): watch … except WatchError: continue`` with
its own bound and its own silence when the rounds ran out (review of #3199).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from redis.asyncio.client import Pipeline
from redis.exceptions import RedisError, WatchError

# Writes at once to the same keys each read them again after a lost transaction; past this
# many rounds (a flood at one key) the caller is told, as ``WatchContended``.
WATCH_ROUNDS = 8


class WatchContendedError(RedisError):
    """Every round lost its transaction to another write. A ``RedisError``, so a caller
    that treats the store as down does so here too unless it answers this case itself."""


async def watched[T](redis: Redis, attempt: Callable[[Pipeline], Awaitable[T]]) -> T:
    """Run ``attempt`` (WATCH, reads, MULTI, writes, EXECUTE on the pipeline it is given)
    until one round's transaction lands; ``WatchContendedError`` after ``WATCH_ROUNDS``."""
    async with redis.pipeline(transaction=True) as pipe:
        for _ in range(WATCH_ROUNDS):
            try:
                return await attempt(pipe)
            except WatchError:
                continue
    raise WatchContendedError(f"lost {WATCH_ROUNDS} rounds to other writes")
