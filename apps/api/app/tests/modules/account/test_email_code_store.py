"""``email_code_store``: an address's sign-in codes, each with its own account, tries and
deadline."""

from __future__ import annotations

import json
import time
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.account import email_code_store as store

_SETTINGS = Settings(jwt_secret="x" * 40)
_ADDRESS = "maya@example.com"
_KEY = store.code_key(_SETTINGS, _ADDRESS)


def _digest(code: str) -> str:
    return store.code_digest(_SETTINGS, _ADDRESS, code)


async def _send(redis, code: str, user=None, *, sent: bool | None) -> None:
    await store.stage(redis, _SETTINGS, _ADDRESS, code, user)
    await store.finish(redis, _SETTINGS, _ADDRESS, code, user, sent=sent)


async def test_each_lost_answer_keeps_its_own_account(fake_redis):
    first, second = uuid4(), uuid4()
    await _send(fake_redis, "111111", first, sent=None)
    await _send(fake_redis, "222222", second, sent=None)
    assert await store.try_code(fake_redis, _KEY, _digest("222222"), 5) == str(second)


async def test_a_lost_answer_ends_at_its_own_deadline(fake_redis):
    await _send(fake_redis, "111111", sent=None)
    await _send(fake_redis, "222222", sent=None)
    # The first code's life ran out; the later one's keeps the hash alive.
    uncertain = store.uncertain_key(_KEY)
    first = json.loads(await fake_redis.hget(uncertain, _digest("111111")))
    first[2] = time.time() - 1
    await fake_redis.hset(uncertain, _digest("111111"), json.dumps(first))
    with pytest.raises(store.WrongCode):
        await store.try_code(fake_redis, _KEY, _digest("111111"), 5)
    assert await store.try_code(fake_redis, _KEY, _digest("222222"), 5) == ""


async def test_a_confirmed_send_ends_the_lost_ones(fake_redis):
    await _send(fake_redis, "111111", sent=None)
    await _send(fake_redis, "222222", sent=True)
    with pytest.raises(store.WrongCode):
        await store.try_code(fake_redis, _KEY, _digest("111111"), 5)


async def test_wrong_tries_count_against_every_kept_code(fake_redis):
    await _send(fake_redis, "111111", sent=True)
    await _send(fake_redis, "222222", sent=None)
    for _ in range(5):
        with pytest.raises(store.WrongCode) as wrong:
            await store.try_code(fake_redis, _KEY, _digest("999999"), 5)
    assert wrong.value.ended
    with pytest.raises(store.NoCode):
        await store.try_code(fake_redis, _KEY, _digest("222222"), 5)


async def test_wrong_tries_end_codes_whose_sends_lost_their_answers(fake_redis):
    await _send(fake_redis, "111111", sent=None)
    for _ in range(5):
        with pytest.raises(store.WrongCode) as wrong:
            await store.try_code(fake_redis, _KEY, _digest("999999"), 5)
    assert wrong.value.ended
    with pytest.raises(store.NoCode):
        await store.try_code(fake_redis, _KEY, _digest("111111"), 5)


async def test_staged_delivery_survives_a_failed_resend(fake_redis):
    user = uuid4()
    await store.stage(fake_redis, _SETTINGS, _ADDRESS, "111111", user)
    assert 598 <= await fake_redis.ttl(store.staged_key(_KEY)) <= 600
    # The first delivery succeeded but Redis was down for finish().
    await _send(fake_redis, "222222", sent=False)
    assert await store.try_code(fake_redis, _KEY, _digest("111111"), 5) == str(user)


async def test_confirmed_code_lives_ten_minutes(fake_redis):
    await _send(fake_redis, "111111", sent=True)
    assert 598 <= await fake_redis.ttl(_KEY) <= 600
