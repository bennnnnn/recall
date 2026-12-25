"""The question-free memory blocks are tied to the generation read before their facts.

``memblock:{user}`` used to be a plain key: a memory write that committed after a
turn read its facts, but before the turn stored the block, invalidated first and
was then overwritten by the stale block, served for ``memory_cache_ttl`` (300 s).
A "forget X" could still be injected for five minutes.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.memory import (
    MemoryLoadReport,
    cache,
    get_memory_block,
    invalidate_memory_block,
    retrieval,
    selection,
)
from app.modules.memory.retrieval import MemoryScope
from app.tests.fakes import fake_session, make_user


def _memory(text: str) -> MagicMock:
    m = MagicMock()
    m.type = "fact"
    m.text = text
    m.confidence = 0.9
    m.status = "active"
    m.sensitivity = "normal"
    m.importance = 0.5
    m.updated_at = 0
    m.last_confirmed_at = None
    return m


def _user() -> MagicMock:
    return make_user(name=None)


async def test_memory_block_write_racing_a_memory_write_is_never_served(fake_redis):
    user = _user()
    session = fake_session()
    settings = Settings(memory_whole_store_max_facts=0, memory_cache_ttl=300)
    loads = 0

    async def load(*_args, **_kwargs):
        nonlocal loads
        loads += 1
        if loads == 1:
            # A memory job commits "forget hiking" while this turn holds the old rows.
            await invalidate_memory_block(user.id)
            return [_memory("Likes hiking")]
        return [_memory("Likes chess")]

    with patch("app.modules.memory.retrieval.load_relevant_memories", side_effect=load):
        first = await get_memory_block(session, user, settings)
        second = await get_memory_block(session, user, settings)

    assert "Likes hiking" in first
    assert "Likes hiking" not in second
    assert "Likes chess" in second


async def test_memory_block_cache_hit_under_the_same_generation(fake_redis):
    user = _user()
    load = AsyncMock(return_value=[_memory("Likes hiking")])
    with patch("app.modules.memory.retrieval.load_relevant_memories", load):
        first = await get_memory_block(
            fake_session(), user, Settings(memory_whole_store_max_facts=0)
        )
        second = await get_memory_block(
            fake_session(), user, Settings(memory_whole_store_max_facts=0)
        )

    assert second == first
    load.assert_awaited_once()


@pytest.mark.parametrize(
    "stored",
    [
        "Likes hiking",  # written before blocks carried their generation
        "stale-generation\nLikes hiking",
    ],
)
async def test_read_block_cache_misses_without_the_current_generation(fake_redis, stored):
    user_id = uuid4()
    key = cache.memory_block_key(user_id)
    await fake_redis.set(cache.memory_generation_key(user_id), "current")
    await fake_redis.set(key, stored)

    block, tag = await cache.read_block_cache(fake_redis, user_id, key)

    assert block is None
    assert tag == "current"


async def test_read_block_cache_without_a_generation_key_uses_zero(fake_redis):
    user_id = uuid4()
    key = cache.memory_block_key(user_id)
    await cache.write_block_cache(fake_redis, key, "0", "Line one\nLine two", 60)

    block, tag = await cache.read_block_cache(fake_redis, user_id, key)

    assert (block, tag) == ("Line one\nLine two", "0")


async def test_invalidate_memory_block_retries_once(fake_redis):
    user_id = uuid4()
    key = cache.memory_block_key(user_id)
    await fake_redis.set(key, "0\nold")
    calls = 0

    def flaky_client():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConnectionError("blip")
        return fake_redis

    with patch("app.modules.memory.cache.get_redis_client", side_effect=flaky_client):
        await invalidate_memory_block(user_id)

    assert calls == 2
    assert await fake_redis.exists(key) == 0
    assert await fake_redis.get(cache.memory_generation_key(user_id)) is not None


async def test_invalidate_memory_block_failure_logs_a_warning(caplog):
    user_id = uuid4()
    with (
        patch(
            "app.modules.memory.cache.get_redis_client",
            side_effect=ConnectionError("redis down"),
        ),
        caplog.at_level(logging.WARNING, logger="app.modules.memory.cache"),
    ):
        await invalidate_memory_block(user_id)

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert str(user_id) in warnings[0].getMessage()


async def test_invalidation_drops_every_scoped_block(fake_redis):
    """Every block a turn can store, each scope read for real."""
    user_id = uuid4()
    settings = Settings(memory_whole_store_max_facts=0)
    scopes: tuple[MemoryScope, ...] = ("work", "ambient", "self", "query")
    suffixes: set[str] = set()
    with (
        patch.object(retrieval, "load_relevant_memories", AsyncMock(return_value=[])),
        patch("app.modules.memory.repository.list_for_user", AsyncMock(return_value=[])),
    ):
        for private in (False, True):
            user = make_user(id=user_id, memory_enabled=True, memory_include_sensitive=private)
            for scope in scopes:
                for exclude in (False, True):
                    # A store small enough is served whole: these read one too large for it.
                    with patch.object(selection, "select_whole_store", return_value=None):
                        await get_memory_block(
                            fake_session(), user, settings, scope=scope, exclude_sensitive=exclude
                        )
            key = cache.memory_block_key(user_id, private_allowed=private)
            stored = await fake_redis.keys(f"{key}*")
            suffixes |= {name.removeprefix(key) for name in stored}
    assert suffixes == set(cache._BLOCK_SUFFIXES)

    await invalidate_memory_block(user_id)
    assert await fake_redis.keys(f"memblock*{user_id}*") == []


async def test_a_block_with_private_facts_is_never_read_with_their_switch_off(fake_redis):
    """A turn that read the account before Include sensitive topics went off stores its block
    after it, under the new generation: only a turn with the switch on may read it."""
    settings = Settings()
    private = _memory("Has asthma")
    user_id = uuid4()

    async def block(sensitive: bool) -> str | None:
        user = make_user(id=user_id, memory_enabled=True, memory_include_sensitive=sensitive)
        with (
            patch.object(retrieval, "get_redis_client", return_value=fake_redis),
            patch("app.modules.memory.repository.list_for_user", AsyncMock(return_value=[private])),
            patch.object(retrieval, "without_unasked_private", side_effect=lambda rows: []),
        ):
            return await retrieval._whole_store_block(
                AsyncMock(), user, settings, report=MemoryLoadReport()
            )

    assert "asthma" in (await block(True) or "")
    assert "asthma" not in (await block(False) or "")
    keys = {
        cache.memory_query_scoped_key(user_id, "g", "q", exclude_sensitive=x, private_allowed=p)
        for x in (False, True)
        for p in (False, True)
    }
    assert len(keys) == 4


@pytest.mark.parametrize("scope", ["work", "ambient", "self", "standing", "query", "warmed"])
async def test_every_cached_scope_keeps_the_two_switch_settings_apart(fake_redis, scope):
    """The same check on a store too big to read whole, for each block a turn may cache."""
    settings = Settings(memory_whole_store_max_facts=0)
    user_id = uuid4()
    asks = scope in ("query", "warmed")

    def account(sensitive: bool) -> MagicMock:
        return make_user(
            id=user_id, name=None, memory_enabled=True, memory_include_sensitive=sensitive
        )

    def usable(user, _rows=None):
        return [_memory("Has asthma")] if user.memory_include_sensitive else []

    async def loaded(_session, user, *_args, **_kwargs):
        return usable(user)

    async def by_vector(_session, user, *_args, **_kwargs):
        return "\n".join(row.text for row in usable(user))

    def every(rows, *_args, **_kwargs):
        return rows

    with (
        patch.object(retrieval, "get_redis_client", return_value=fake_redis),
        patch.object(cache, "get_redis_client", return_value=fake_redis),
        patch("app.modules.memory.repository.list_for_user", AsyncMock(return_value=[])),
        patch.object(retrieval, "usable_facts", usable),
        patch.object(retrieval, "load_relevant_memories", loaded),
        patch.object(retrieval, "semantic_block_from_vec", by_vector),
        patch.object(retrieval.selection, "select_work_memories", every),
        patch.object(retrieval.selection, "select_profile_memories", every),
        patch("app.gateways.embedding_gateway.get_or_embed_query", AsyncMock(return_value=[0.1])),
        patch("app.core.db.SessionLocal", return_value=fake_session()),
        patch("app.repositories.users.get_by_id", AsyncMock(return_value=account(sensitive=True))),
    ):

        async def block(sensitive: bool) -> str:
            return await get_memory_block(
                fake_session(),
                account(sensitive),
                settings,
                query_text="am I ok to run?" if asks else None,
                scope="query" if asks or scope == "standing" else scope,
            )

        if scope == "warmed":
            await retrieval.warm_semantic_memory_cache(settings, user_id, "am I ok to run?")
        else:
            assert "asthma" in await block(True)
        assert "asthma" not in await block(False)


async def test_no_scope_of_one_switch_setting_shares_a_key_with_another(fake_redis):
    """The block for "what do you know about me" was the default one with private facts allowed:
    both ended in ":s" (review of #3220)."""
    user_id = uuid4()
    keys = [
        f"{cache.memory_block_key(user_id, private_allowed=private)}{suffix}"
        for private in (False, True)
        for suffix in cache._BLOCK_SUFFIXES
    ]
    assert len(set(keys)) == len(keys)
