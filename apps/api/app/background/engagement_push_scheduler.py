"""Periodic engagement pushes: answers ready every minute, nudges back every half hour.

Each cycle builds its pushes (``notifications.engagement``), sends them through Expo as
the reminder cycle does (dead tokens pruned, tickets queued for receipts) and records the
pushes delivered on their users' rows. A send that failed is not recorded: an answer's
push is not tried again, a nudge may go next cycle. ``engagement_push_enabled`` stops both.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import UUID

from redis.asyncio import Redis

from app.background.periodic import (
    CycleLock,
    lock_ttl_yield_next_tick,
    run_locked_cycle,
    start_periodic,
    stop_periodic,
)
from app.core.config import Settings
from app.core.db import SessionLocal
from app.core.redis import get_redis_client
from app.gateways.expo_push_gateway import MAX_MESSAGES_PER_REQUEST, HoldReason
from app.modules.notifications import engagement
from app.modules.notifications import push as push_notifications
from app.modules.notifications.engagement_state import (
    defer_unseen_replies,
    forget_unseen_replies,
)
from app.repositories import push_tokens as push_repo

logger = logging.getLogger(__name__)

_ANSWERS = "engagement_answers"
ANSWERS_LOCK_KEY = "recall:engagement:answers:lock"
ANSWERS_INTERVAL_SECONDS = 60
# Refreshed before every Expo request (see push_scheduler.LOCK_TTL_SECONDS).
ANSWERS_LOCK_TTL_SECONDS = 2 * ANSWERS_INTERVAL_SECONDS

_NUDGES = "engagement_nudges"
NUDGES_LOCK_KEY = "recall:engagement:nudges:lock"
NUDGES_INTERVAL_SECONDS = 30 * 60
# Refreshed before every Expo request, so a crashed holder costs at most this tick.
NUDGES_LOCK_TTL_SECONDS = lock_ttl_yield_next_tick(NUDGES_INTERVAL_SECONDS)
# How long one nudge cycle keeps reading pages of quiet users; the rest go next cycle.
NUDGE_CYCLE_BUDGET_SECONDS = 120
# Where a cycle out of time stopped (the last user id read); the next cycle goes on there.
NUDGES_CURSOR_KEY = "recall:engagement:nudges:after"
NUDGES_CURSOR_TTL_SECONDS = 24 * 60 * 60


def _enabled(settings: Settings) -> bool:
    return settings.push_enabled and settings.engagement_push_enabled


async def send_engagement_pushes(
    settings: Settings,
    redis: Redis,
    pushes: list[engagement.EngagementPush],
    keep_lock: Callable[[], Awaitable[bool]],
    attempted: set[UUID] | None = None,
) -> tuple[int, bool]:
    """Send the pushes and record the delivered ones; how many users were reached, and
    whether the cycle must stop (Expo throttled it, or the lock was lost).

    A push Expo may have taken (an ambiguous answer) is recorded too: sent again, it
    would show twice. ``attempted`` collects the users whose push was tried: sent to
    Expo, or with no device to send to.
    """
    if not pushes:
        return 0, False
    tried = attempted if attempted is not None else set()
    async with SessionLocal() as session:
        tokens = await push_repo.list_for_users(session, list({p.user_id for p in pushes}))
    pairs = engagement.messages_for(pushes, tokens)
    tried.update({p.user_id for p in pushes} - {push.user_id for _, push in pairs})
    reached: dict[UUID, engagement.EngagementPush] = {}
    for start in range(0, len(pairs), MAX_MESSAGES_PER_REQUEST):
        if not await keep_lock():
            logger.warning("Engagement cycle lost its lock; stopping before the next send")
            return await _record(reached), True
        chunk = pairs[start : start + MAX_MESSAGES_PER_REQUEST]
        tried.update(push.user_id for _, push in chunk)
        result = await push_notifications.dispatch_expo([message for message, _ in chunk], settings)
        holds = result.holds or [None] * len(chunk)
        for (_message, push), ok, hold in zip(chunk, result.delivered, holds, strict=False):
            if ok or (hold is not None and hold.reason is HoldReason.AMBIGUOUS):
                reached[push.user_id] = push
        await _prune_and_queue(redis, result)
        if result.throttled:
            logger.warning("Engagement cycle throttled by Expo; stopping")
            return await _record(reached), True
    return await _record(reached), False


async def _prune_and_queue(redis: Redis, result: push_notifications.PushSendResult) -> None:
    if result.receipt_tickets:
        await push_notifications.enqueue_push_receipts(redis, result.receipt_tickets)
    if not result.invalid_tokens:
        return
    async with SessionLocal() as session:
        for expo_token in result.invalid_tokens:
            try:
                await push_repo.delete_by_token(session, expo_token)
                logger.info("Pruned invalid push token=%s", expo_token[:20])
            except Exception:
                logger.warning("Failed to prune push token", exc_info=True)


async def _record(reached: dict[UUID, engagement.EngagementPush]) -> int:
    if not reached:
        return 0
    async with SessionLocal() as session:
        count = await engagement.record_sent(session, reached.values())
        await session.commit()
    return count


async def _answers_cycle(settings: Settings, lock: CycleLock) -> None:
    redis = get_redis_client()
    async with SessionLocal() as session:
        batch = await engagement.answer_ready_pushes(session, redis, now=datetime.now(UTC))
    await defer_unseen_replies(redis, batch.deferred)
    attempted: set[UUID] = set()
    try:
        sent, _stopped = await send_engagement_pushes(
            settings, redis, batch.pushes, lock.refresh, attempted
        )
    finally:
        # Tried once whatever became of it (a record that failed after a delivered send
        # included): an answer's push never repeats a minute later. A push a stopped cycle
        # never tried stays for the next minute.
        tried = [p.entry for p in batch.pushes if p.entry and p.user_id in attempted]
        await forget_unseen_replies(redis, [*batch.settled, *tried])
    if sent:
        logger.info("Answer-ready pushes sent count=%s", sent)


async def _nudge_cursor(redis: Redis) -> UUID | None:
    """Where the last cycle that ran out of time stopped; None to start from the first user."""
    try:
        raw = await redis.get(NUDGES_CURSOR_KEY)
        return UUID(raw.decode() if isinstance(raw, bytes) else raw) if raw else None
    except Exception:
        logger.warning("Nudge cursor unreadable; starting from the first user", exc_info=True)
        return None


async def _keep_nudge_cursor(redis: Redis, after: UUID | None) -> None:
    try:
        if after is None:
            await redis.delete(NUDGES_CURSOR_KEY)
        else:
            await redis.set(NUDGES_CURSOR_KEY, str(after), ex=NUDGES_CURSOR_TTL_SECONDS)
    except Exception:
        logger.warning("Nudge cursor not kept", exc_info=True)


async def _nudges_cycle(settings: Settings, lock: CycleLock) -> None:
    redis = get_redis_client()
    now = datetime.now(UTC)
    stop_at = time.monotonic() + NUDGE_CYCLE_BUDGET_SECONDS
    # A cycle out of time goes on next cycle from where it stopped, not from the first user:
    # restarted each time, the users past the budget were never read.
    after = await _nudge_cursor(redis)
    sent = 0
    while True:
        start = after
        async with SessionLocal() as session:
            pushes, after = await engagement.nudge_page(session, redis, now=now, after=start)
        reached, stopped = await send_engagement_pushes(settings, redis, pushes, lock.refresh)
        sent += reached
        # A page read with nothing to send is progress too: the worker's heartbeat moves.
        if stopped or not await lock.refresh():
            after = start  # this page's unsent users are read again next cycle
            break
        if after is None:
            break
        if time.monotonic() >= stop_at:
            logger.info("Nudge cycle used its time budget; the rest go next cycle")
            break
    await _keep_nudge_cursor(redis, after)
    if sent:
        logger.info("Nudge pushes sent count=%s", sent)


async def run_answers_cycle(settings: Settings) -> None:
    await run_locked_cycle(
        name="engagement answers",
        lock_key=ANSWERS_LOCK_KEY,
        lock_ttl_seconds=ANSWERS_LOCK_TTL_SECONDS,
        interval_seconds=ANSWERS_INTERVAL_SECONDS,
        enabled=_enabled(settings),
        fn=_answers_cycle,
        settings=settings,
    )


async def run_nudges_cycle(settings: Settings) -> None:
    await run_locked_cycle(
        name="engagement nudges",
        lock_key=NUDGES_LOCK_KEY,
        lock_ttl_seconds=NUDGES_LOCK_TTL_SECONDS,
        interval_seconds=NUDGES_INTERVAL_SECONDS,
        enabled=_enabled(settings),
        fn=_nudges_cycle,
        settings=settings,
    )


async def start_engagement_push_scheduler(settings: Settings) -> None:
    await start_periodic(
        name=_ANSWERS,
        interval_seconds=ANSWERS_INTERVAL_SECONDS,
        enabled=_enabled(settings),
        cycle=run_answers_cycle,
        settings=settings,
    )
    await start_periodic(
        name=_NUDGES,
        interval_seconds=NUDGES_INTERVAL_SECONDS,
        enabled=_enabled(settings),
        cycle=run_nudges_cycle,
        settings=settings,
    )


async def stop_engagement_push_scheduler() -> None:
    await stop_periodic(_ANSWERS)
    await stop_periodic(_NUDGES)
