"""A restore from an older backup deletes again the accounts deleted since it was taken.

The privacy pages promise a backup never brings back a deleted account (review of #3136):
the sweep notes each deleted account outside the database, and the replay deletes again
every one the restored database still holds.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import fakeredis.aioredis
import pytest

from app.background import data_retention_scheduler
from app.modules.account import replay_deletions
from app.modules.account.deletion_ledger import (
    KEEP_SECONDS,
    LEDGER_KEY,
    deleted_since,
    drop_expired,
    record_deleted,
)
from app.tests.fakes import FakeSessionCM, fake_session

_DAY = 24 * 60 * 60


@pytest.mark.asyncio
async def test_deleted_since_lists_the_accounts_deleted_from_that_time() -> None:
    redis = fakeredis.aioredis.FakeRedis()
    before, after, later = uuid4(), uuid4(), uuid4()
    await record_deleted(redis, before, now=1_000 * _DAY)
    await record_deleted(redis, after, now=1_002 * _DAY)
    await record_deleted(redis, later, now=1_003 * _DAY)
    assert await deleted_since(redis, 1_001 * _DAY) == [after, later]


@pytest.mark.asyncio
async def test_a_retried_sweep_keeps_the_first_time() -> None:
    redis = fakeredis.aioredis.FakeRedis()
    user_id = uuid4()
    await record_deleted(redis, user_id, now=1_000 * _DAY)
    await record_deleted(redis, user_id, now=1_005 * _DAY)
    assert await deleted_since(redis, 1_001 * _DAY) == []
    assert await deleted_since(redis, 1_000 * _DAY) == [user_id]


@pytest.mark.asyncio
async def test_records_older_than_every_backup_are_dropped() -> None:
    redis = fakeredis.aioredis.FakeRedis()
    old, new = uuid4(), uuid4()
    await record_deleted(redis, old, now=1_000 * _DAY)
    await record_deleted(redis, new, now=1_000 * _DAY + KEEP_SECONDS + 1)
    assert await drop_expired(redis, now=1_000 * _DAY + KEEP_SECONDS + 1) == 1
    assert await redis.zcard(LEDGER_KEY) == 1
    assert await deleted_since(redis, 0) == [new]


@pytest.mark.parametrize("apply", [False, True])
@pytest.mark.asyncio
async def test_replay_deletes_only_accounts_the_restore_brought_back(apply: bool) -> None:
    redis = fakeredis.aioredis.FakeRedis()
    back, gone = uuid4(), uuid4()
    since = datetime(2026, 12, 12, 4, tzinfo=UTC)
    await record_deleted(redis, back, now=since.timestamp() + 60)
    await record_deleted(redis, gone, now=since.timestamp() + 120)
    users = {back: SimpleNamespace(id=back)}
    delete = AsyncMock()
    with (
        patch.object(replay_deletions, "get_redis_client", lambda: redis),
        patch.object(replay_deletions, "SessionLocal", lambda: FakeSessionCM(fake_session())),
        patch.object(
            replay_deletions.users_repo,
            "get_by_id",
            AsyncMock(side_effect=lambda _session, user_id: users.get(user_id)),
        ),
        patch.object(replay_deletions, "delete_account", delete),
    ):
        assert await replay_deletions.replay(since, apply=apply) == (1, 2)
    if apply:
        delete.assert_awaited_once()
        assert delete.await_args is not None
        assert delete.await_args.args[3] is users[back]
    else:
        delete.assert_not_awaited()


def test_replay_refuses_a_time_without_its_zone() -> None:
    with pytest.raises(SystemExit):
        replay_deletions.main(["2026-12-12T04:00:00"])


@pytest.mark.asyncio
async def test_records_expire_without_another_deletion() -> None:
    """Review of #3136: the 35 days hold even when nobody else deletes an account."""
    redis = fakeredis.aioredis.FakeRedis()
    await record_deleted(redis, uuid4(), now=1_000 * _DAY)
    assert await drop_expired(redis, now=1_000 * _DAY + KEEP_SECONDS - 1) == 0
    assert await drop_expired(redis, now=1_000 * _DAY + KEEP_SECONDS + 1) == 1
    assert await redis.zcard(LEDGER_KEY) == 0


@pytest.mark.asyncio
async def test_the_hourly_retention_cycle_trims_the_ledger() -> None:
    redis = fakeredis.aioredis.FakeRedis()
    await record_deleted(redis, uuid4(), now=0)
    with patch.object(data_retention_scheduler, "get_redis_client", lambda: redis):
        assert await data_retention_scheduler.trim_deletion_ledger() == 1


@pytest.mark.asyncio
async def test_a_trim_redis_refuses_waits_for_the_next_cycle() -> None:
    broken = SimpleNamespace(zremrangebyscore=AsyncMock(side_effect=ConnectionError("down")))
    with patch.object(data_retention_scheduler, "get_redis_client", lambda: broken):
        assert await data_retention_scheduler.trim_deletion_ledger() == 0
