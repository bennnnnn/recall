"""Load the memory block a prompt carries, and say whether it loaded in full.

A read that fails, or a turn whose query embed is unavailable, is reported on the
``MemoryLoadReport`` the caller passes, so the reply can say "I couldn't load your
saved memory just now" instead of "I don't have that saved".

Selection, the cache and the background spawner are called through their modules, so
a test patches the module that defines a name (``selection.format_memory_block``) and
reaches this code too.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, cast
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import background_tasks
from app.core.config import Settings
from app.core.redis import (
    REDIS_FAILURES,
    REDIS_OR_DECODE_FAILURES,
    get_redis_client,
)
from app.core.turn_spend import outside_turn
from app.models.orm import Memory, User
from app.modules.memory import cache, selection
from app.modules.memory.facts import without_unasked_private
from app.modules.memory.profile_name import without_conflicting_names
from app.modules.memory.switch import memory_switch_on, sensitive_memory_on
from app.modules.memory.text import (
    is_diet_health_memory_text,
    is_food_or_diet_query,
    is_sensitive_memory_text,
)

logger = logging.getLogger(__name__)

# A background warm that could not finish: Redis or Postgres down.
_WARM_FAILURES: tuple[type[Exception], ...] = (*REDIS_FAILURES, SQLAlchemyError)

MemoryLoadStatus = Literal["ok", "partial", "unavailable"]
# "query": facts near this question (the default). "profile": those plus the profile
# document, for "what's my job?" and career asks. "self": every fact, on its own budget
# (``memory_self_max_chars``), for "what do you know about me". "work": the stack and what
# the user builds. "ambient": a turn that names nothing personal ("what job do I do
# again"), which reads no query embed on its first token: a small store whole, of a large
# one who the user is (the profile document). Every scope but "work" reads a small store
# whole (``selection.select_whole_store``).
MemoryScope = Literal["query", "profile", "self", "work", "ambient"]
# The cached whole-store block of a store too large to read whole.
_TOO_LARGE = "\x00too-large"
_STATUS_RANK: dict[MemoryLoadStatus, int] = {"ok": 0, "partial": 1, "unavailable": 2}


@dataclass
class MemoryLoadReport:
    """How one turn's memory read went. ``partial``: matched by words only, since
    the query embed was unavailable. ``unavailable``: the read failed."""

    status: MemoryLoadStatus = "ok"
    # Every fact the user has is in the block (``selection.select_whole_store``): no later
    # budget cuts it.
    whole_store: bool = False

    def degrade(self, status: MemoryLoadStatus) -> None:
        if _STATUS_RANK[status] > _STATUS_RANK[self.status]:
            self.status = status


def usable_facts(user: User, rows: list[Memory]) -> list[Memory]:
    """The saved facts a prompt may read: with Include sensitive topics off, no private
    fact the user did not ask Recall to keep (``facts.without_unasked_private``). Every
    read below takes its rows through here: the whole store, the cached scopes and the
    question's, and live talk, which reads the same blocks."""
    return rows if sensitive_memory_on(user) else without_unasked_private(rows)


def _log_inject(user_id: UUID, block: str) -> str:
    logger.info(
        "memory_inject user_id=%s facts=%s packed_chars=%s",
        user_id,
        block.count("\n- "),
        len(block),
    )
    return block


async def semantic_memories_from_vec(
    session: AsyncSession,
    user: User,
    settings: Settings,
    query_vec: list[float],
    *,
    query_text: str | None = None,
    with_profile: bool = False,
) -> list[Memory]:
    from app.modules.memory import repository as memories_repo

    scored = await memories_repo.list_scored_for_user(session, user.id, query_vec)
    usable = {id(memory) for memory in usable_facts(user, [memory for memory, _ in scored])}
    scored = [(memory, score) for memory, score in scored if id(memory) in usable]
    # Nothing near the question means nothing to add: never the whole store.
    return selection.select_memories_semantic(
        scored,
        settings,
        query_text=query_text,
        with_profile=with_profile,
        profile_name=user.name,
    )


async def load_relevant_memories(
    session: AsyncSession,
    user: User,
    settings: Settings,
    *,
    query_text: str | None = None,
    query_vec: list[float] | None = None,
    lexical: bool = False,
    with_profile: bool = False,
    report: MemoryLoadReport | None = None,
) -> list[Memory]:
    """Facts for the prompt: by vector, by shared words (``lexical``), or by priority."""
    if not memory_switch_on(user):
        return []
    from app.modules.memory import repository as memories_repo

    try:
        if query_vec is not None:
            return await semantic_memories_from_vec(
                session,
                user,
                settings,
                query_vec,
                query_text=query_text,
                with_profile=with_profile,
            )
        all_memories = usable_facts(
            user, await memories_repo.list_for_user(session, user.id, include_muted=False)
        )
        if lexical:
            return selection.select_memories_lexical(
                all_memories,
                settings,
                query_text=query_text,
                with_profile=with_profile,
                profile_name=user.name,
            )
        return selection.select_memories_for_prompt(all_memories, settings, profile_name=user.name)
    except Exception:
        logger.warning("Memory retrieval failed for user_id=%s", user.id, exc_info=True)
        if report is not None:
            report.degrade("unavailable")
        return []


def filter_surface_memories(
    memories: list[Memory],
    *,
    exclude_sensitive: bool,
    query_text: str | None = None,
) -> list[Memory]:
    if not exclude_sensitive:
        return memories
    keep_diet = bool(query_text) and is_food_or_diet_query(query_text or "")
    kept: list[Memory] = []
    for memory in memories:
        tagged = (memory.sensitivity or "normal") != "normal"
        sensitive = tagged or is_sensitive_memory_text(memory.text)
        if not sensitive:
            kept.append(memory)
            continue
        if keep_diet and is_diet_health_memory_text(memory.text):
            kept.append(memory)
    return kept


async def semantic_block_from_vec(
    session: AsyncSession,
    user: User,
    settings: Settings,
    query_vec: list[float],
    *,
    exclude_sensitive: bool,
    query_text: str | None = None,
    with_profile: bool = False,
    report: MemoryLoadReport | None = None,
) -> str:
    memories = await load_relevant_memories(
        session,
        user,
        settings,
        query_vec=query_vec,
        query_text=query_text,
        with_profile=with_profile,
        report=report,
    )
    memories = filter_surface_memories(
        memories, exclude_sensitive=exclude_sensitive, query_text=query_text
    )
    return selection.format_memory_block(memories, max_chars=settings.memory_inject_max_chars)


async def warm_semantic_memory_cache(
    settings: Settings,
    user_id: UUID,
    query_text: str,
    *,
    exclude_sensitive: bool = False,
    with_profile: bool = False,
) -> None:
    """After an embed miss, store the semantic block for the scope the turn read."""
    from app.core.db import SessionLocal
    from app.gateways import embedding_gateway
    from app.repositories import users as users_repo

    cleaned = query_text.strip()
    if not cleaned:
        return
    try:
        query_vec = await embedding_gateway.get_or_embed_query(settings, user_id, cleaned)
        if not query_vec:
            return
        redis = get_redis_client()
        gen_before = await redis.get(cache.memory_generation_key(user_id))
        async with SessionLocal() as session:
            user = await users_repo.get_by_id(session, user_id)
            if user is None or not memory_switch_on(user):
                return
            report = MemoryLoadReport()
            block = await semantic_block_from_vec(
                session,
                user,
                settings,
                query_vec,
                exclude_sensitive=exclude_sensitive,
                query_text=cleaned,
                with_profile=with_profile,
                report=report,
            )
            gen_after = await redis.get(cache.memory_generation_key(user_id))
            if gen_before != gen_after or report.status != "ok":
                return
            query_key = cache.memory_query_scoped_key(
                user_id,
                gen_before,
                cleaned,
                exclude_sensitive=exclude_sensitive,
                with_profile=with_profile,
                private_allowed=sensitive_memory_on(user),
            )
            await cache.write_query_block_cache(query_key, block, settings)
    except _WARM_FAILURES:
        logger.debug("Background semantic memory warm failed", exc_info=True)


async def get_memory_block(
    session: AsyncSession,
    user: User,
    settings: Settings,
    *,
    query_text: str | None = None,
    exclude_sensitive: bool = False,
    scope: MemoryScope = "query",
    report: MemoryLoadReport | None = None,
) -> str:
    """The memory block for one prompt; ``report`` says if it loaded in full.

    A saved fact that names the user differently from their profile is left out
    (``profile_name``): the prompt calls them by one name.
    """
    if not memory_switch_on(user):
        return ""
    block = await _scoped_block(
        session,
        user,
        settings,
        query_text=query_text,
        exclude_sensitive=exclude_sensitive,
        scope=scope,
        report=report if report is not None else MemoryLoadReport(),
    )
    return without_conflicting_names(block, user.name)


async def _scoped_block(
    session: AsyncSession,
    user: User,
    settings: Settings,
    *,
    query_text: str | None,
    exclude_sensitive: bool,
    scope: MemoryScope,
    report: MemoryLoadReport,
) -> str:
    if scope == "work":
        return await _cached_block(
            session,
            user,
            settings,
            suffix="w",
            exclude_sensitive=exclude_sensitive,
            report=report,
            select=lambda rows: selection.select_work_memories(
                rows, settings, profile_name=user.name
            ),
        )
    whole = await _whole_store_block(session, user, settings, report=report)
    if whole is not None:
        report.whole_store = report.status != "unavailable"
        return whole
    if scope == "ambient":
        return await _cached_block(
            session,
            user,
            settings,
            suffix="p",
            exclude_sensitive=exclude_sensitive,
            report=report,
            select=lambda rows: selection.select_profile_memories(
                rows, settings, profile_name=user.name
            ),
        )
    # "What do you know about me" lists what the user told, private facts too: they are
    # theirs, and they asked (live QA, 2026-11-22: the peanut allergy was left out). With
    # Include sensitive topics off, only the private facts they asked Recall to keep.
    exclude_sensitive = exclude_sensitive and scope != "self"
    if scope == "self":
        # Every fact, on a budget of its own: the question asks for all of them.
        return await _cached_block(
            session,
            user,
            settings,
            suffix="s",
            exclude_sensitive=exclude_sensitive,
            report=report,
            select=lambda rows: selection.select_every_fact(rows, settings, profile_name=user.name),
            max_chars=settings.memory_self_max_chars,
            say_left_out=True,
        )
    if not (query_text and settings.semantic_memory_enabled):
        return await _cached_block(
            session,
            user,
            settings,
            suffix="",
            exclude_sensitive=exclude_sensitive,
            report=report,
            select=None,
        )
    return await _query_block(
        session,
        user,
        settings,
        query_text=query_text.strip(),
        exclude_sensitive=exclude_sensitive,
        with_profile=scope == "profile",
        report=report,
    )


async def _whole_store_block(
    session: AsyncSession,
    user: User,
    settings: Settings,
    *,
    report: MemoryLoadReport,
) -> str | None:
    """The block of every fact when the store is small enough to read whole, else None.

    Cached under the memory generation like the other blocks, "too large" included, so a
    large store costs one cache read before its query read.
    """
    redis = get_redis_client()
    cache_key = f"{cache.memory_block_key(user.id, private_allowed=sensitive_memory_on(user))}:all"
    generation: str | None = None
    try:
        cached, generation = await cache.read_block_cache(redis, user.id, cache_key)
        if cached is not None:
            return None if cached == _TOO_LARGE else cached
    except Exception:
        logger.info("Memory whole-store cache read failed", exc_info=True)
    from app.modules.memory import repository as memories_repo

    try:
        rows = usable_facts(
            user, await memories_repo.list_for_user(session, user.id, include_muted=False)
        )
    except Exception:
        logger.warning("Memory retrieval failed for user_id=%s", user.id, exc_info=True)
        report.degrade("unavailable")
        return ""
    whole = selection.select_whole_store(rows, settings, profile_name=user.name)
    block = (
        _TOO_LARGE
        if whole is None
        else selection.format_memory_block(whole, max_chars=settings.memory_inject_max_chars)
    )
    if generation is not None:
        try:
            await cache.write_block_cache(
                redis, cache_key, generation, block, settings.memory_cache_ttl
            )
        except Exception:
            logger.info("Memory whole-store cache write failed", exc_info=True)
    return None if whole is None else _log_inject(user.id, block)


def _log_warm_failure(task: asyncio.Task[None]) -> None:
    """A failed cache warm is a bug: the warm itself swallows an outage (``_WARM_FAILURES``)."""
    if task.cancelled() or (exc := task.exception()) is None:
        return
    logger.warning("Semantic memory warm failed", exc_info=exc)


async def _query_block(
    session: AsyncSession,
    user: User,
    settings: Settings,
    *,
    query_text: str,
    exclude_sensitive: bool,
    with_profile: bool,
    report: MemoryLoadReport,
) -> str:
    redis = get_redis_client()
    try:
        generation = await redis.get(cache.memory_generation_key(user.id))
    except REDIS_FAILURES:
        logger.debug("Memory generation read failed", exc_info=True)
        generation = None
    query_key = cache.memory_query_scoped_key(
        user.id,
        generation,
        query_text,
        exclude_sensitive=exclude_sensitive,
        with_profile=with_profile,
        private_allowed=sensitive_memory_on(user),
    )
    try:
        cached = await redis.get(query_key)
        if cached is not None:
            return cast(str, cached)
    except REDIS_FAILURES:
        logger.debug("Memory query cache read failed", exc_info=True)

    from app.gateways import embedding_gateway

    # End the reads before the embedding (a provider round trip): the whole-store read
    # left the session's transaction open, holding its pool connection across the wait
    # (CLAUDE.md "Transaction ownership"). Nothing here writes.
    await session.commit()
    query_vec = await embedding_gateway.get_or_embed_query(
        settings,
        user.id,
        query_text,
        embed_timeout=settings.memory_query_embed_timeout_seconds,
    )
    if query_vec is not None:
        block = await semantic_block_from_vec(
            session,
            user,
            settings,
            query_vec,
            exclude_sensitive=exclude_sensitive,
            query_text=query_text,
            with_profile=with_profile,
            report=report,
        )
        # A failed read is never cached: the next turn tries again.
        if report.status == "ok":
            await cache.write_query_block_cache(query_key, block, settings)
        return _log_inject(user.id, block)

    logger.warning(
        "Memory query embed unavailable; matching facts by words user_id=%s",
        user.id,
    )
    report.degrade("partial")
    memories = await load_relevant_memories(
        session,
        user,
        settings,
        query_text=query_text,
        lexical=True,
        with_profile=with_profile,
        report=report,
    )
    memories = filter_surface_memories(
        memories, exclude_sensitive=exclude_sensitive, query_text=query_text
    )
    # Not cached: the warm below stores the real block for this same key.
    block = selection.format_memory_block(memories, max_chars=settings.memory_inject_max_chars)

    async def warm() -> None:
        # Never waited for by the turn, so never its cost (``turn_spend.outside_turn``).
        await outside_turn(
            warm_semantic_memory_cache(
                settings,
                user.id,
                query_text,
                exclude_sensitive=exclude_sensitive,
                with_profile=with_profile,
            )
        )

    warm_task = background_tasks.create_background_task(warm(), name="warm_semantic_memory_cache")
    warm_task.add_done_callback(_log_warm_failure)
    return _log_inject(user.id, block)


async def _cached_block(
    session: AsyncSession,
    user: User,
    settings: Settings,
    *,
    suffix: str,
    exclude_sensitive: bool,
    report: MemoryLoadReport,
    select: Callable[[list[Memory]], list[Memory]] | None,
    max_chars: int | None = None,
    say_left_out: bool = False,
) -> str:
    """A block that does not depend on the question: everything, or the work scope.
    ``max_chars``: its budget, the prompt's usual one when None; ``say_left_out``: the block
    says how many facts did not fit (every fact was asked for)."""
    redis = get_redis_client()
    key = cache.memory_block_key(user.id, private_allowed=sensitive_memory_on(user))
    cache_key = f"{key}:{suffix}" if suffix else key
    if exclude_sensitive:
        cache_key = f"{cache_key}{'x' if suffix else ':x'}"
    generation: str | None = None
    try:
        cached, generation = await cache.read_block_cache(redis, user.id, cache_key)
        if cached is not None:
            return cached
    except REDIS_OR_DECODE_FAILURES:
        logger.debug("Memory block cache read failed", exc_info=True)

    if select is None:
        memories = await load_relevant_memories(session, user, settings, report=report)
    else:
        from app.modules.memory import repository as memories_repo

        try:
            memories = select(
                usable_facts(
                    user,
                    await memories_repo.list_for_user(session, user.id, include_muted=False),
                )
            )
        except Exception:
            logger.warning("Memory retrieval failed for user_id=%s", user.id, exc_info=True)
            report.degrade("unavailable")
            memories = []
    memories = filter_surface_memories(memories, exclude_sensitive=exclude_sensitive)
    budget = settings.memory_inject_max_chars if max_chars is None else max_chars
    block = selection.format_memory_block(memories, max_chars=budget, say_left_out=say_left_out)
    # No generation read (Redis failed) means nothing to tie the block to: not cached.
    if report.status == "ok" and generation is not None:
        try:
            await cache.write_block_cache(
                redis, cache_key, generation, block, settings.memory_cache_ttl
            )
        except REDIS_FAILURES:
            logger.debug("Memory block cache write failed", exc_info=True)
    return _log_inject(user.id, block)
