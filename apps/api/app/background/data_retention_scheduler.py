"""Hourly: delete data nothing reads any more, a batch at a time.

- Chats never sent to, older than ``abandoned_draft_chat_hours``: the phone makes one on
  the first keystroke, and a killed app left a row the user could neither see nor delete.
- Daily usage rows older than ``usage_daily_retention_days``: quota reads today's row, and
  one row per user per active day was kept for ever.
- Shared answer-photo copies older than ``answer_photo_cache_days`` (``images.photo_cache``):
  their record has expired, and no account owns them to delete them.
- Saved facts about what the user was doing then, unsaid for their page's span, fade
  (``memory.fading``): marked superseded, not deleted.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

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
from app.gateways.storage_gateway import UnconfiguredStorageGateway, get_storage_gateway
from app.modules.account import deletion_ledger
from app.modules.conversation import service as conversation_service
from app.modules.images import photo_cache
from app.modules.memory import fade_stale_facts, invalidate_memory_block
from app.repositories import usage as usage_repo

logger = logging.getLogger(__name__)

_NAME = "data_retention"
LOCK_KEY = "recall:data_retention:lock"

_Delete = Callable[[AsyncSession, int], Awaitable[int]]


async def _delete_in_batches(
    settings: Settings, delete_batch: _Delete, keep_going: Callable[[], Awaitable[bool]]
) -> int:
    """Run ``delete_batch`` until a batch comes back short, the budget is spent or the lock
    is lost; each batch commits on its own."""
    batch = max(1, settings.data_retention_delete_batch)
    budget = max(batch, settings.data_retention_max_deletes_per_cycle)
    deleted = 0
    while deleted < budget and await keep_going():
        async with SessionLocal() as session:
            removed = await delete_batch(session, batch)
            await session.commit()
        deleted += removed
        if removed < batch:
            break
    return deleted


async def run_retention(settings: Settings, keep_going: Callable[[], Awaitable[bool]]) -> int:
    now = datetime.now(UTC)
    drafts_before = now - timedelta(hours=max(1, settings.abandoned_draft_chat_hours))
    usage_before = (now - timedelta(days=max(1, settings.usage_daily_retention_days))).date()
    drafts = await _delete_in_batches(
        settings,
        lambda session, limit: conversation_service.delete_abandoned_drafts(
            session, drafts_before, limit=limit
        ),
        keep_going,
    )
    usage = await _delete_in_batches(
        settings,
        lambda session, limit: usage_repo.delete_before(session, usage_before, limit=limit),
        keep_going,
    )
    if drafts or usage:
        logger.info("Data retention deleted drafts=%s usage_days=%s", drafts, usage)
    return drafts + usage


async def fade_memories(settings: Settings, keep_going: Callable[[], Awaitable[bool]]) -> int:
    """Fade stale facts a batch at a time, each batch committed, then drop the memory caches
    of the users whose facts faded."""
    # The clock moves only on the chat-history index (``fading.confirm_said_again``): with it
    # off, a fact talked about every week would fade, so nothing does (review of #3012).
    if not (settings.memory_fading_enabled and settings.chat_history_rag_enabled):
        return 0
    batch = max(1, settings.data_retention_delete_batch)
    budget = max(batch, settings.data_retention_max_deletes_per_cycle)
    users: set[UUID] = set()
    faded = 0
    now = datetime.now(UTC)
    while faded < budget and await keep_going():
        async with SessionLocal() as session:
            changed = await fade_stale_facts(session, now, limit=batch)
            await session.commit()
        users.update(changed)
        faded += len(changed)
        if len(changed) < batch:
            break
    for user_id in users:
        await invalidate_memory_block(user_id)
    if faded:
        logger.info("Memory fading superseded facts=%s users=%s", faded, len(users))
    return faded


async def _retention_cycle(settings: Settings, lock: CycleLock) -> None:
    await run_retention(settings, lock.refresh)
    await sweep_shared_photos(settings, lock.refresh)
    await fade_memories(settings, lock.refresh)
    await trim_deletion_ledger()


async def trim_deletion_ledger() -> int:
    """Drop deleted-account records older than every backup (35 days, as the deletion page
    says); a failure waits for the next cycle."""
    try:
        return await deletion_ledger.drop_expired(get_redis_client(), now=time.time())
    except Exception:
        logger.warning("Deletion ledger trim failed", exc_info=True)
        return 0


async def sweep_shared_photos(
    settings: Settings, keep_going: Callable[[], Awaitable[bool]] | None = None
) -> int:
    """Delete the shared answer-photo copies that aged out; a failure waits for the next
    cycle. ``keep_going`` refreshes the cycle's lock between batches."""
    gateway = get_storage_gateway(settings)
    if isinstance(gateway, UnconfiguredStorageGateway):
        return 0
    try:
        return await photo_cache.sweep_expired(
            settings, gateway, get_redis_client(), keep_going=keep_going
        )
    except Exception:
        logger.warning("Answer photo cache sweep failed", exc_info=True)
        return 0


async def run_data_retention_cycle(settings: Settings) -> None:
    await run_locked_cycle(
        name="data retention",
        lock_key=LOCK_KEY,
        lock_ttl_seconds=lock_ttl_yield_next_tick(settings.data_retention_interval_seconds),
        interval_seconds=settings.data_retention_interval_seconds,
        enabled=settings.data_retention_interval_seconds > 0,
        fn=_retention_cycle,
        settings=settings,
    )


async def start_data_retention_scheduler(settings: Settings) -> None:
    await start_periodic(
        name=_NAME,
        interval_seconds=settings.data_retention_interval_seconds,
        enabled=settings.data_retention_interval_seconds > 0,
        cycle=run_data_retention_cycle,
        settings=settings,
    )


async def stop_data_retention_scheduler() -> None:
    await stop_periodic(_NAME)
