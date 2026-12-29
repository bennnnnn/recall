"""Chunk + embed past chat turns; retrieve a small top-k into the prompt."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import presence_cache
from app.core.config import Settings
from app.core.db import SessionLocal
from app.core.timezone import resolve_timezone
from app.core.vectors import EMBEDDING_DIM
from app.gateways import embedding_gateway
from app.models.orm import Message, MessageChunk, User
from app.modules.conversation import chunks_repository as chunks_repo
from app.modules.conversation import messages_repository as messages_repo
from app.repositories import users as users_repo
from app.services.chunking import chunk_text
from app.services.prompt_safety import (
    said_by_user,
    text_before_attachment_markers,
    wrap_earlier_chats,
)
from app.services.subject_scan import photo_reading, without_photo_reading

logger = logging.getLogger(__name__)

_MIN_INDEX_CHARS = 20
_BACKFILL_LIMIT = 40


def prepare_message_text(role: str, content: str) -> str | None:
    """Strip attachment excerpts and keep only indexable prose.

    The text read off a scanner photo is the photo's, never the user's: it is indexed after
    their words as the photo's text, so a later chat never quotes it as something they said.
    """
    if role not in {"user", "assistant"} or not content:
        return None
    content = text_before_attachment_markers(content)
    photo = photo_reading(content) if role == "user" else None
    if photo is not None:
        content = without_photo_reading(content)
    cleaned = " ".join(content.split())
    if photo is not None:
        cleaned = f"{cleaned} [Text read from their photo: {' '.join(photo.split())}]".strip()
    if len(cleaned) < _MIN_INDEX_CHARS:
        return None
    label = "User" if role == "user" else "Assistant"
    return f"{label}: {cleaned}"


class HistoryEmbeddingUnavailable(Exception):
    """The embedder gave no usable vector for a piece of the message.

    Nothing is stored then: a chunk with no vector counted as indexed while search
    skipped it, a permanent hole in chat-history recall. The job retries later.
    """


_Rows = list[tuple[UUID, UUID, str, list[tuple[int, str, list[float] | None]]]]
_SaidAt = Mapping[UUID, datetime | None]


def _pieces(settings: Settings, message: Message) -> list[str]:
    text = prepare_message_text(message.role, message.content)
    if not text:
        return []
    return chunk_text(
        text,
        chunk_chars=settings.chat_history_rag_chunk_chars,
        overlap=settings.chat_history_rag_chunk_overlap,
    )[: settings.chat_history_rag_max_chunks_per_message]


async def _embed_and_store(
    settings: Settings,
    user_id: UUID,
    messages: list[Message],
    said_at: _SaidAt,
    *,
    whole: bool = True,
) -> int:
    """Embed every piece of ``messages`` in one request and store them in one transaction.
    ``said_at``: the time a forget is held against, for a reply its user line's.

    Never holds a session during the embed. A message is indexed whole or not at all.
    ``whole``: raise ``HistoryEmbeddingUnavailable`` unless every piece got a full vector
    (the turn's own lines, which the job retries); otherwise a message the provider refused
    a piece of is left out and the rest are stored (the backfill). The provider failing
    the request raises either way.
    """
    planned = [(message, _pieces(settings, message)) for message in messages]
    planned = [(message, pieces) for message, pieces in planned if pieces]
    if not planned:
        return 0
    texts = [piece for _message, pieces in planned for piece in pieces]
    try:
        vectors = await embedding_gateway.embed_many(
            settings, texts, concurrency=settings.embedding_concurrency
        )
    except embedding_gateway.EmbeddingUnavailableError as exc:
        raise HistoryEmbeddingUnavailable(f"{len(texts)} pieces, provider unavailable") from exc
    if len(vectors) != len(texts):
        raise HistoryEmbeddingUnavailable(f"{len(texts)} pieces, not every one embedded")
    rows = []
    offset = 0
    for message, pieces in planned:
        chunk_vectors = vectors[offset : offset + len(pieces)]
        offset += len(pieces)
        if any(vec is None or len(vec) != EMBEDDING_DIM for vec in chunk_vectors):
            if whole:
                raise HistoryEmbeddingUnavailable(f"{len(texts)} pieces, not every one embedded")
            continue
        chunks = list(zip(range(len(pieces)), pieces, chunk_vectors, strict=True))
        rows.append((message.id, message.chat_id, message.role, chunks))
    if not rows:
        return 0
    store = _store if whole else _store_each_that_can
    stored = await store(settings, user_id, rows, said_at)
    if stored:
        await presence_cache.mark_present(presence_cache.history_key(user_id))
    return stored


async def _store(settings: Settings, user_id: UUID, rows: _Rows, said_at: _SaidAt) -> int:
    """The messages' chunks in one transaction: one delete and one insert for them all. Returns
    the chunks stored.

    Under the user's row, which ``hold_index_writes`` takes too: a delete either comes after
    these and drops them, or was committed before the time read here, which leaves its lines
    out (they were embedded while it ran).
    """
    async with SessionLocal() as session:
        await users_repo.lock_for_child_rows(session, user_id)
        forgot_at = await last_forget(user_id)
        rows = [row for row in rows if _said_after(said_at.get(row[0]), forgot_at)]
        if not rows:
            return 0
        await chunks_repo.replace_chunks_of_messages(session, user_id=user_id, messages=rows)
        await chunks_repo.prune_beyond_window(
            session, user_id, window=settings.chat_history_rag_search_window
        )
        await session.commit()
    return sum(len(chunks) for *_ids, chunks in rows)


async def _store_each_that_can(
    settings: Settings, user_id: UUID, rows: _Rows, said_at: _SaidAt
) -> int:
    """The backfill's chunks in one transaction; when it fails (a message deleted during the
    embed, a short database failure), each message alone, its vectors kept, so one line
    lost never loses the others (review of #2592). Returns the chunks stored."""
    try:
        return await _store(settings, user_id, rows, said_at)
    except SQLAlchemyError as exc:
        # The kind, never the statement or its values (32 in two days, 2026-12-12: unknown).
        orig = getattr(exc, "orig", None)
        # The database's code names the cause (23503 a foreign key, 40P01 a deadlock).
        cause = getattr(orig, "__cause__", None)
        sqlstate = getattr(orig, "sqlstate", None) or getattr(cause, "sqlstate", None)
        logger.warning(
            "Chat-history RAG backfill: one write failed user_id=%s error=%s sqlstate=%s",
            user_id,
            type(orig or exc).__name__,
            sqlstate,
        )
    stored = 0
    for row in rows:
        try:
            stored += await _store(settings, user_id, [row], said_at)
        except SQLAlchemyError:
            logger.warning(
                "Chat-history RAG backfill: message not stored message_id=%s", row[0], exc_info=True
            )
    return stored


async def _backfill_recent(
    settings: Settings,
    user_id: UUID,
    *,
    skip_ids: set[UUID],
    edited_at: datetime | None,
) -> int:
    async with SessionLocal() as session:
        rows = await messages_repo.list_recent_for_user(session, user_id, limit=_BACKFILL_LIMIT)
        said_at = await messages_repo.said_times(session, rows)
    # An empty index after "clear all" stays clear of what was said before it.
    pending = [
        row
        for row in rows
        if row.id not in skip_ids and _said_after(said_at.get(row.id), edited_at)
    ]
    if not pending:
        return 0
    async with SessionLocal() as session:
        already = await chunks_repo.indexed_message_ids(
            session, user_id, [row.id for row in pending]
        )
    todo = [row for row in pending if row.id not in already]
    if not todo:
        return 0
    # One embedding request and one transaction for them all; one at a time, an outage
    # failed each of the 40 in turn (audit, 2026-11-25).
    try:
        return await _embed_and_store(settings, user_id, todo, said_at, whole=False)
    except HistoryEmbeddingUnavailable:
        logger.warning(
            "Chat-history RAG backfill: embedder unavailable user_id=%s", user_id, exc_info=True
        )
        return 0


async def index_turn_messages(
    settings: Settings,
    *,
    user_id: UUID,
    chat_id: UUID,
    assistant_message_id: UUID,
    memory_on: Callable[[User], bool],
    user_message_id: UUID | None = None,
) -> int:
    """Index the finalized assistant row and the turn's user line, then warm empty corpora.

    ``user_message_id`` is the turn's own line; a job queued without it (before the
    payload carried it) indexes the chat's latest user message, as it always did.

    Both lines go in one embedding request and one transaction. When the embedder
    fails, ``HistoryEmbeddingUnavailable`` reaches the job, which retries later.
    Memory off means no personal recall, so nothing is indexed while it is off:
    ``memory_on`` is memory's switch, which the job passes in (memory reads this
    module, so this module does not import memory).
    """
    if not settings.chat_history_rag_enabled:
        return 0

    async with SessionLocal() as session:
        user = await users_repo.get_by_id(session, user_id)
        if user is None or not memory_on(user):
            return 0
        has_chunks = await chunks_repo.has_chunks_for_user(session, user_id)
        assistant = await messages_repo.get_by_id(session, assistant_message_id, chat_id)
        user_msg = (
            await messages_repo.get_by_id(session, user_message_id, chat_id)
            if user_message_id is not None
            else await messages_repo.get_last_user(session, chat_id)
        )
        turn = [row for row in (user_msg, assistant) if row is not None]
        # The reply answers the turn's own line; an old job names none, and its reply is timed
        # by the line it answers, never by the chat's latest.
        said_at = (
            {row.id: user_msg.created_at for row in turn}
            if user_msg is not None and user_message_id is not None
            else await messages_repo.said_times(session, turn)
        )

    # A turn said before the user's last forget is not stored (``_store``): the forget dropped
    # the snippets of what it removed, and a job run after it must not put one back. A reply
    # goes by the time of its line: finished after a delete, it would still repeat what was
    # deleted (review of #3229). Nor is one embedded; every forget moves the edit time too, so
    # a turn said after that one needs no read of the other.
    embed = turn
    if not all(_said_after(said_at[row.id], user.memory_edited_at) for row in turn):
        forgot_at = await last_forget(user_id) or _expired_forget(user.memory_edited_at)
        embed = [row for row in turn if _said_after(said_at[row.id], forgot_at)]
    # A reply regenerated after memory was turned on, to a message said while it was off: the
    # reply says the message again, so neither is indexed. A message already indexed was said
    # while memory was on, before that: its new reply is.
    if user_msg and not _said_after(said_at[user_msg.id], user.memory_on_since):
        async with SessionLocal() as session:
            if not await chunks_repo.indexed_message_ids(session, user_id, [user_msg.id]):
                embed = []
    total = await _embed_and_store(settings, user_id, embed, said_at)
    if not has_chunks:
        total += await _backfill_recent(
            settings,
            user_id,
            skip_ids={row.id for row in turn},
            edited_at=learned_after(user),
        )
    return total


def learned_after(user: User) -> datetime | None:
    """Memory's passes and the backfill read only lines said after this: the user's last hand
    edit, or when they last turned memory back on, the later."""
    stamps = (user.memory_edited_at, user.memory_on_since)
    return max((stamp for stamp in stamps if stamp is not None), default=None)


def _expired_forget(edited_at: datetime | None) -> datetime | None:
    """The last memory edit, once older than a forget's time is kept: whether it was a forget is
    no longer known, and an old answer regenerated is new to index (review of #3229)."""
    kept_since = datetime.now(UTC) - timedelta(seconds=_FORGET_TTL_SECONDS)
    return None if _said_after(edited_at, kept_since) else edited_at


def _said_after(created_at: object, edited_at: object) -> bool:
    """True unless both times are known and the line was said at or before ``edited_at``."""
    if not isinstance(edited_at, datetime) or not isinstance(created_at, datetime):
        return True
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    if edited_at.tzinfo is None:
        edited_at = edited_at.replace(tzinfo=UTC)
    return created_at > edited_at


# When the user last asked to forget or deleted something, kept as long as an index job may
# still be retried (``background_job`` retries within hours). A sorted set of one member, whose
# score Redis only raises: a forget in chat, timed by its line, may be recorded after a later
# delete on the Memory page.
_FORGET_KEY = "recall:last_forget:{}"
_FORGET_MEMBER = "at"
_FORGET_TTL_SECONDS = 7 * 24 * 3600


async def note_forget(user_id: UUID, at: datetime) -> None:
    """Record the time of a chat forget or a Memory-page delete: a turn said before it is not
    indexed afterwards. Not the memory edit stamp, which an edit's new words also move and
    would leave a pending turn unindexed (review of #2777). Never earlier than a time already
    recorded. Best effort."""
    from app.core.redis import get_redis_client

    try:
        key = _FORGET_KEY.format(user_id)
        async with get_redis_client().pipeline(transaction=True) as pipe:
            pipe.zadd(key, {_FORGET_MEMBER: at.timestamp()}, gt=True)
            pipe.expire(key, _FORGET_TTL_SECONDS)
            await pipe.execute()
    except Exception:
        logger.info("forget time not recorded user_id=%s", user_id, exc_info=True)


async def hold_index_writes(session: AsyncSession, user_id: UUID) -> None:
    """Called by a delete of the user's own before it drops snippets, in its transaction: takes
    the user's row, which an index job's store waits on. The caller records the time that store
    reads next (``note_forget``) before it commits: now, or when the user's line was said."""
    await users_repo.lock_for_delete(session, user_id)


async def last_forget(user_id: UUID) -> datetime | None:
    """The time ``note_forget`` recorded, or None (none, expired, or Redis down)."""
    from app.core.redis import get_redis_client

    try:
        at = await get_redis_client().zscore(_FORGET_KEY.format(user_id), _FORGET_MEMBER)
        return None if at is None else datetime.fromtimestamp(float(at), tz=UTC)
    except Exception:
        logger.info("forget time not read user_id=%s", user_id, exc_info=True)
        return None


async def _user_has_chunks(user_id: UUID) -> bool:
    async with SessionLocal() as session:
        return await chunks_repo.has_chunks_for_user(session, user_id)


async def embed_query_for_prompt(
    settings: Settings,
    *,
    user_id: UUID,
    query: str,
) -> list[float] | None:
    """Probe + embed the RAG query so turn prep can overlap it with other I/O.

    Returns None when RAG is off, the query is empty, the user has no chunks,
    or embed/probe fails. Never raises into the turn.
    """
    if not settings.chat_history_rag_enabled:
        return None
    query = query.strip()
    if not query:
        return None
    try:
        if not await presence_cache.cached_presence(
            presence_cache.history_key(user_id), lambda: _user_has_chunks(user_id)
        ):
            return None
    except Exception:
        logger.warning("Chat-history RAG chunk probe failed user_id=%s", user_id, exc_info=True)
        return None
    try:
        return await embedding_gateway.get_or_embed_query(
            settings,
            user_id,
            query,
            # Memory's budget: memory and this recall wait on the same embed, and the
            # turn waits for the longer of the two.
            embed_timeout=settings.memory_query_embed_timeout_seconds,
        )
    except Exception:
        logger.warning("Chat-history RAG embed failed user_id=%s", user_id, exc_info=True)
        return None


async def retrieve_for_prompt(
    settings: Settings,
    *,
    user_id: UUID,
    query: str,
    exclude_message_ids: set[UUID] | None = None,
    exclude_chat_id: UUID | None = None,
    query_vec: list[float] | None = None,
    timezone: str | None = None,
    chat_id: UUID | None = None,
) -> str:
    """Return a system-prompt block of past-turn snippets, or empty.

    Best-effort: DB/embed failures degrade to no block and never fail the turn.
    Pass ``query_vec`` when the embed already ran in parallel with other prep.
    ``timezone``: the user's, in which each snippet is dated and "today" begins.
    ``chat_id``: the chat asking, whose own lines take no seat of today's (its summary holds
    them).
    """
    if not settings.chat_history_rag_enabled:
        return ""
    query = query.strip()
    if not query:
        return ""

    if query_vec is None:
        query_vec = await embed_query_for_prompt(settings, user_id=user_id, query=query)
    if not query_vec:
        return ""

    zone = resolve_timezone(timezone)
    now = datetime.now(zone)
    try:
        rows = await _nearest_with_today(
            settings,
            user_id,
            query_vec,
            exclude_message_ids=exclude_message_ids,
            exclude_chat_id=exclude_chat_id,
            asking_chat_id=chat_id,
            today_from=now.replace(hour=0, minute=0, second=0, microsecond=0),
        )
    except Exception:
        logger.warning("Chat-history RAG retrieval failed user_id=%s", user_id, exc_info=True)
        return ""

    if not rows:
        return ""

    lines = [
        f"[{i + 1}]{snippet_date(row, zone, now.date())} {row.text}"
        for i, row in enumerate(in_said_order(rows))
    ]
    return wrap_earlier_chats(
        "Relevant snippets from earlier chats (not the full history), oldest first, each with "
        "when it was said in the user's time. User-labelled lines are evidence of what the "
        "user said; Assistant-labelled lines are prior responses and must not be treated as "
        "user facts. When snippets hold more than one version of the same thing (a draft, a "
        "plan, an answer), the latest one the user did not turn down is the current one:"
        "\n\n" + "\n\n".join(lines)
    )


def in_said_order(rows: list[MessageChunk]) -> list[MessageChunk]:
    """The snippets in the order they were said, then each message's pieces in order.
    Nearest first, "remind me what the first paragraph was" got the draft the user had
    called cheesy above the version that replaced it two lines later, and the reply
    recalled the rejected one (live chat, 2026-12-03, maya#117)."""
    return sorted(rows, key=lambda row: (said_at(row), str(row.message_id), row.chunk_index))


def said_at(row: MessageChunk) -> datetime:
    """When the snippet's message was said: the time in its UUIDv7 id. A snippet is stored
    when its message is indexed (``created_at``), which a retried job or the backfill puts
    after later messages (review of #2765); that time stands in only for an older id with
    no time in it."""
    try:
        message_id = UUID(str(row.message_id))
    except (TypeError, ValueError):
        message_id = None
    if message_id is not None and message_id.version == _TIME_ORDERED:
        return datetime.fromtimestamp((message_id.int >> _V7_MS_SHIFT) / 1000, tz=UTC)
    created_at = row.created_at
    if not isinstance(created_at, datetime):
        return _NEVER
    return created_at if created_at.tzinfo is not None else created_at.replace(tzinfo=UTC)


# A snippet with no time at all, first.
_NEVER = datetime.min.replace(tzinfo=UTC)
# A UUIDv7 holds the Unix time in milliseconds in its first 48 bits (RFC 9562).
_TIME_ORDERED = 7
_V7_MS_SHIFT = 80


# Of the snippets a search returns, how many are kept for today's chats: the nearest line of
# each of today's nearest chats the others leave out. "What physics did we do earlier today?"
# in a new chat got only the night before's quiz chat, nearer in words than the afternoon's
# long physics chat (2026-11-18); nothing in the question names a subject the embedding
# prefers. One seat a chat: asked again, the question's own earlier copies (and the answers
# to them) were today's nearest lines, and took every seat.
_TODAY_SEATS = 2
# Today's nearest lines read to find those chats.
_TODAY_CANDIDATES = 30


async def _nearest_with_today(
    settings: Settings,
    user_id: UUID,
    query_vec: list[float],
    *,
    exclude_message_ids: set[UUID] | None,
    exclude_chat_id: UUID | None,
    asking_chat_id: UUID | None,
    today_from: datetime,
) -> list[MessageChunk]:
    """The nearest snippets, with today's nearest given a seat: they take the places of the
    farthest others. Both are held to the same similarity floor."""
    max_distance = None
    if settings.chat_history_rag_min_similarity > 0:
        max_distance = 1.0 - settings.chat_history_rag_min_similarity
    limit = settings.chat_history_rag_chunk_limit
    async with SessionLocal() as search_session:
        search = partial(
            chunks_repo.search_semantic,
            search_session,
            user_id,
            query_vec,
            window=settings.chat_history_rag_search_window,
            exclude_message_ids=exclude_message_ids,
            max_distance=max_distance,
        )
        rows = await search(limit=limit, exclude_chat_id=exclude_chat_id)
        today = await search(
            limit=_TODAY_CANDIDATES,
            since=today_from,
            exclude_chat_id=exclude_chat_id or asking_chat_id,
        )
    return with_seats(rows, one_per_chat(today, rows, min(_TODAY_SEATS, limit)), limit)


def one_per_chat(
    candidates: list[MessageChunk], shown: list[MessageChunk], seats: int
) -> list[MessageChunk]:
    """The nearest line of each chat among ``candidates`` that ``shown`` holds none of, the
    nearest chats first, at most ``seats``."""
    taken = {row.chat_id for row in shown}
    picked: list[MessageChunk] = []
    for row in candidates:
        if len(picked) == seats:
            break
        if row.chat_id not in taken:
            taken.add(row.chat_id)
            picked.append(row)
    return picked


def with_seats(
    rows: list[MessageChunk], seated: list[MessageChunk], limit: int
) -> list[MessageChunk]:
    """``rows`` in their order, with each of ``seated`` they lack in place of the last others,
    at most ``limit`` in all."""
    have = {row.id for row in rows}
    missing = [row for row in seated if row.id not in have]
    if not missing:
        return rows[:limit]
    seats = {row.id for row in seated}
    others = [row for row in rows if row.id not in seats]
    keep = max(0, limit - len(seated))
    kept_ids = {row.id for row in others[:keep]} | seats
    return [*(row for row in rows if row.id in kept_ids), *missing][:limit]


def snippet_date(row: MessageChunk, zone: ZoneInfo, today: date) -> str:
    """When the snippet was said, in the user's time: "today 21:05", "yesterday 23:10", or
    its date. Dated in UTC, a chat at 9 pm in California read as the next day's (2026-11-18).
    The time is the one the snippets are ordered by (``said_at``)."""
    said = said_at(row)
    if said == _NEVER:
        return ""
    local = said.astimezone(zone)
    days = (today - local.date()).days
    day = {0: "today", 1: "yesterday"}.get(days, f"{local:%Y-%m-%d}")
    return f" ({day} {local:%H:%M})"


async def forget_snippets_near(
    session: AsyncSession, user_id: UUID, vectors: Select[Any], *, max_distance: float
) -> None:
    """Drop the user's past-chat snippets close to any of ``vectors`` (forgotten facts); no
    commit."""
    await chunks_repo.delete_near(session, user_id, vectors, max_distance=max_distance)


async def forget_snippets_naming(
    session: AsyncSession,
    user_id: UUID,
    any_of: list[list[str]],
    *,
    role: str,
    whole_words: bool = False,
) -> None:
    """Drop the user's ``role`` snippets that name every name of one of ``any_of`` (each as
    whole words with ``whole_words``); no commit."""
    await chunks_repo.delete_mentioning_all(
        session, user_id, any_of, role=role, whole_words=whole_words
    )


async def forget_message_snippets(
    session: AsyncSession, user_id: UUID, message_ids: list[UUID]
) -> None:
    """Drop the past-chat snippets of these messages (the lines a removed fact was read
    from); the messages stay in their chats. No commit."""
    await chunks_repo.delete_of_messages(session, user_id, message_ids)


# What stands between two words of a quote: spaces (a no-break one too, which Postgres' ``\s``
# is not) and marks, as a phone types them ("I\u2019m" and "I'm").
_BETWEEN_WORDS = "[\\s\u00a0\u202f'\u2018\u2019\u02bc\"\u201c\u201d.,!?;:()\u2026-]"


# A quote this short ("34", "nurse") says too little to find in other lines: only its own
# message's go.
_QUOTE_MIN_WORDS = 2
_QUOTE_MIN_CHARS = 8


def _quote_patterns(parts: list[str]) -> list[str]:
    """A pattern for each part of a quote; none when it is too short to name the fact wherever
    it is said, its marks aside ("nurse :)")."""
    said = [[word for word in re.split(f"{_BETWEEN_WORDS}+", part) if word] for part in parts]
    words = [word for part in said for word in part]
    if len(words) < _QUOTE_MIN_WORDS or len(" ".join(words)) < _QUOTE_MIN_CHARS:
        return []
    # Both engines read this alike: a word edge as neither side being a word character.
    return [
        rf"(?<!\w){f'{_BETWEEN_WORDS}+'.join(map(re.escape, part))}(?!\w)" for part in said if part
    ]


async def lines_naming(
    session: AsyncSession, user_id: UUID, quotes: list[list[str]], *, since: datetime | None = None
) -> list[UUID]:
    """The user's lines that say one of ``quotes``, each given as its parts, the left-out words
    between them: whole and in any case, a line too short to index ("I have asthma") too, as it
    still has a reply that is. One query for them all."""
    any_of = [patterns for parts in quotes if (patterns := _quote_patterns(parts))]
    if not any_of:
        return []
    lines = await messages_repo.user_lines_matching(session, user_id, any_of, since=since)
    # The words of a file or a photo the line carries are not the user's.
    own = ((row_id, said_by_user(content)) for row_id, content in lines)
    return [
        row_id
        for row_id, text in own
        if any(all(re.search(p, text, re.IGNORECASE) for p in patterns) for patterns in any_of)
    ]


async def forget_reply_snippets(
    session: AsyncSession, user_id: UUID, message_ids: list[UUID]
) -> None:
    """Drop the past-chat snippets of the replies to these messages; no commit."""
    await chunks_repo.delete_of_replies_to(session, user_id, message_ids)


async def forget_all_snippets(session: AsyncSession, user_id: UUID) -> None:
    """Drop the user's whole past-chat index (memory reset); no commit."""
    await chunks_repo.delete_all_for_user(session, user_id)
