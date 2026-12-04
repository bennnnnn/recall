"""The per-user memory write lock: one writer at a time over a user's facts.

A chat line's "forget …" is done before its reply (``chat_command``), so it is the one
writer someone waits on. While it waits it says so (``note_user_write_waiting``): a
background writer takes no lock then, and a pass's model call gives way to it
(``unless_user_waits``). "Remember …", then "forget that" 10 s later, met the remember
turn's pass (or a new account's history scan) holding the lock, and a forget that waited
3 s said it couldn't remove the fact (pre-launch test S7, 2026-12-01).
"""

import asyncio
import logging
from collections.abc import Awaitable
from uuid import UUID

from app.core.redis import REDIS_FAILURES, get_redis_client
from app.core.redis_lock import acquire_lock, refresh_lock, release_lock
from app.exceptions import DomainError, RedisUnavailableError

logger = logging.getLogger(__name__)

# How long a holder that died keeps the lock. A holder at work keeps it as long as it
# works (``keep_memory_write_lock``): a pass of several model calls (consolidation merges
# pair after pair) outlasted a fixed 150 s and let a second writer in (audit, 2026-11-25).
_MEMORY_WRITE_LOCK_TTL = 150
_MEMORY_WRITE_LOCK_REFRESH_SECONDS = _MEMORY_WRITE_LOCK_TTL / 3
_DELETE_LOCK_RETRY_ATTEMPTS = 4
_DELETE_LOCK_RETRY_DELAY_SECONDS = 0.15
# A waiting forget renews its mark each try; one that died leaves it this long at most.
_USER_WAITING_TTL = 30
# How often a pass's model call looks for a waiting forget.
_YIELD_POLL_SECONDS = 0.5


class MemoryWriteLockBusyError(DomainError):
    """Another write holds the user's memory; 409 ``memory_busy``."""

    status_code = 409
    default_code = "memory_busy"

    def __init__(self, user_id: UUID) -> None:
        super().__init__("Memory is being updated right now — try again in a moment.")
        self.user_id = user_id


def memory_write_lock_key(user_id: UUID) -> str:
    return f"memwrite:{user_id}"


def _user_waiting_key(user_id: UUID) -> str:
    return f"memwrite-wait:{user_id}"


async def take_memory_write_lock(user_id: UUID) -> str | None:
    """The per-user memory write lock's token, or None while another write holds it.

    A Redis error raises ``RedisUnavailableError`` (fail closed): Redis cannot say who
    holds the lock, so nothing writes, and an edit the user waits on answers 503.
    """
    try:
        return await acquire_lock(
            get_redis_client(), memory_write_lock_key(user_id), _MEMORY_WRITE_LOCK_TTL
        )
    except Exception as exc:
        raise RedisUnavailableError() from exc


async def acquire_memory_write_lock(user_id: UUID) -> str | None:
    """The lock for a background writer: None while held, while a forget the user waits on
    wants it, or while Redis is down.

    Either way the job retries after a backoff (``skipped_lock``), failing closed.
    """
    if await user_write_waiting(user_id):
        logger.info("Memory write lock left to a waiting forget user_id=%s", user_id)
        return None
    try:
        return await take_memory_write_lock(user_id)
    except RedisUnavailableError:
        # Not contention: the caller's "lock held" line follows, and this says why.
        logger.warning(
            "Memory write lock unavailable (Redis error) user_id=%s", user_id, exc_info=True
        )
        return None


def keep_memory_write_lock(user_id: UUID, token: str | None) -> asyncio.Task[None] | None:
    """Refresh the lock's TTL while its holder works, so model calls under it can take
    as long as they take; ``stop_keeping`` ends it, before the release."""
    if not token:
        return None
    return asyncio.create_task(_keep(user_id, token), name="memory-write-lock-keeper")


def stop_keeping(keeper: asyncio.Task[None] | None) -> None:
    if keeper is not None:
        keeper.cancel()


async def _keep(user_id: UUID, token: str) -> None:
    key = memory_write_lock_key(user_id)
    while True:
        await asyncio.sleep(_MEMORY_WRITE_LOCK_REFRESH_SECONDS)
        try:
            kept = await refresh_lock(get_redis_client(), key, token, _MEMORY_WRITE_LOCK_TTL)
        except Exception:
            # A blip: the next refresh tries again, well inside the TTL.
            logger.info("Memory write lock refresh failed user_id=%s", user_id, exc_info=True)
            continue
        if not kept:
            # Expired or taken over (Redis lost it): the writes' snapshot checks stand.
            logger.warning("Memory write lock lost while held user_id=%s", user_id)
            return


async def release_memory_write_lock(user_id: UUID, token: str | None) -> None:
    """Release only when ``token`` still owns the lock."""
    if not token:
        return
    try:
        await release_lock(get_redis_client(), memory_write_lock_key(user_id), token)
    except REDIS_FAILURES:
        logger.debug("Memory write lock release failed", exc_info=True)


async def acquire_memory_write_lock_or_raise(user_id: UUID) -> str:
    """The lock for a hand edit, retried briefly; ``MemoryWriteLockBusyError`` if held.

    Redis down raises ``RedisUnavailableError`` at once (503 unavailable). It read as held,
    so an outage said "Memory is being updated" (409 ``memory_busy``) after four tries.
    """
    for attempt in range(_DELETE_LOCK_RETRY_ATTEMPTS):
        token = await take_memory_write_lock(user_id)
        if token:
            return token
        if attempt < _DELETE_LOCK_RETRY_ATTEMPTS - 1:
            await asyncio.sleep(_DELETE_LOCK_RETRY_DELAY_SECONDS)
    raise MemoryWriteLockBusyError(user_id)


async def note_user_write_waiting(user_id: UUID) -> None:
    """Mark that a write the user waits on wants the lock (again on each try)."""
    try:
        await get_redis_client().set(_user_waiting_key(user_id), "1", ex=_USER_WAITING_TTL)
    except Exception:
        logger.info("Memory write wait mark failed user_id=%s", user_id, exc_info=True)


async def clear_user_write_waiting(user_id: UUID) -> None:
    try:
        await get_redis_client().delete(_user_waiting_key(user_id))
    except Exception:
        logger.info("Memory write wait clear failed user_id=%s", user_id, exc_info=True)


async def user_write_waiting(user_id: UUID) -> bool:
    """Whether a write the user waits on wants the lock; False when Redis cannot say (the
    lock itself still keeps one writer at a time)."""
    try:
        return bool(await get_redis_client().exists(_user_waiting_key(user_id)))
    except Exception:
        logger.info("Memory write wait read failed user_id=%s", user_id, exc_info=True)
        return False


async def unless_user_waits[T](
    user_id: UUID, work: Awaitable[T], *, after_seconds: float
) -> tuple[bool, T | None]:
    """``(True, result)`` once ``work`` ends; ``(False, None)`` once a forget has waited
    ``after_seconds`` (as this holder saw it, on its own clock) for the lock this holder
    keeps, with ``work`` cancelled: the holder writes nothing and lets go, and its lines
    are read again later."""
    loop = asyncio.get_running_loop()
    task = asyncio.ensure_future(work)
    seen_at: float | None = None
    try:
        while True:
            done, _pending = await asyncio.wait({task}, timeout=_YIELD_POLL_SECONDS)
            if done:
                return True, task.result()
            if not await user_write_waiting(user_id):
                seen_at = None
                continue
            seen_at = loop.time() if seen_at is None else seen_at
            if loop.time() - seen_at >= after_seconds:
                logger.info("Memory pass gave way to a waiting forget user_id=%s", user_id)
                return False, None
    finally:
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.info("Memory pass call failed as it stopped", exc_info=True)
