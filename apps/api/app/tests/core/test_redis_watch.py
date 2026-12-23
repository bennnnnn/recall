"""``core/redis_watch.watched``: one optimistic transaction, read again after a lost round."""

from __future__ import annotations

import pytest
from redis.exceptions import WatchError

from app.core import redis_watch


async def test_a_round_lost_to_another_write_is_read_again(fake_redis):
    rounds = []

    async def attempt(pipe):
        rounds.append(1)
        if len(rounds) == 1:
            raise WatchError("another write")
        return "landed"

    assert await redis_watch.watched(fake_redis, attempt) == "landed"
    assert len(rounds) == 2


# Each caller's own loop went quiet when its rounds ran out: a refund was dropped unseen
# (review of #3199). The caller is told.
async def test_every_round_lost_is_told(fake_redis):
    async def attempt(pipe):
        raise WatchError("another write")

    with pytest.raises(redis_watch.WatchContendedError):
        await redis_watch.watched(fake_redis, attempt)
