"""Unprocessed user lines for a memory extraction pass.

Each job must see every user message since the previous successful pass, not
only the current turn. Redis stores a per-chat cursor; the payload transcript
is the fallback when Redis or Neon is unavailable.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import REDIS_FAILURES, REDIS_OR_DECODE_FAILURES, get_redis_client
from app.modules.conversation import history as chat_history
from app.modules.memory.grounding import SourceLine
from app.modules.memory.text import memory_extract_user_text
from app.services.text.text_normalize import cap_text_head_tail

if TYPE_CHECKING:
    from app.models.orm import Message

logger = logging.getLogger(__name__)

_MEMORY_TRANSCRIPT_MAX_CHARS = 4000
_MEMORY_EXTRACT_BACKLOG = 20
# The chat before the unread lines, read as context: what a short line answers, and
# whether the lines go on with a story (a story's start is often a dozen lines back).
# Each message is cut: the user's lines to the first number, replies to the second, and
# the last reply, whose question a short line may answer, to the third.
_CONTEXT_MESSAGES = 16
_CONTEXT_USER_CHARS = 300
_CONTEXT_REPLY_CHARS = 160
_CONTEXT_LAST_REPLY_CHARS = 400
_CURSOR_TTL_SECONDS = 60 * 60 * 24 * 60
# A failed model pass keeps the cursor so the next turn retries the same lines.
# After this many failures in a row the lines are skipped, so one line the model
# always fails on cannot hold back every later line in the chat.
FAILED_PASS_LIMIT = 3
_FAILED_PASS_TTL_SECONDS = 60 * 60 * 24


@dataclass(frozen=True)
class PassLines:
    """The user lines one pass reads: the model's transcript and the lines with their
    messages; ``cursor`` is where a live pass moves once they are read."""

    transcript: str
    sources: tuple[SourceLine, ...] = ()
    cursor: str | None = None
    # The messages just before these lines, oldest first, as (role, text): context,
    # never a source of facts.
    context: tuple[tuple[str, str], ...] = ()


def _cursor_key(user_id: UUID, chat_id: UUID) -> str:
    return f"memory:extract_cursor:{user_id}:{chat_id}"


def _failed_pass_key(user_id: UUID, chat_id: UUID) -> str:
    return f"memory:extract_failures:{user_id}:{chat_id}"


def parse_extract_cursor(raw: str | None) -> tuple[datetime | None, UUID | None]:
    if not raw:
        return None, None
    stamp, sep, id_part = raw.partition("|")
    if not sep or not id_part:
        return None, None
    try:
        return datetime.fromisoformat(stamp), UUID(id_part)
    except ValueError:
        return None, None


# A cut-off for a line sits just before it: the line itself is still read, and indexed.
BEFORE_LINE = timedelta(microseconds=1)


def before_ask(read: PassLines, asks: Callable[[str], bool]) -> datetime | None:
    """Just before the last line of ``read`` that asks for an edit of memory, by ``asks``: lines
    a late pass read after it were said after the edit. The last line of all when none asks
    alone; None without a time."""
    asked = [line.said_at for line in read.sources if line.said_at and asks(line.text)]
    said_at = asked[-1] if asked else parse_extract_cursor(read.cursor)[0]
    return said_at - BEFORE_LINE if said_at is not None else None


def format_extract_cursor(created_at: datetime, message_id: UUID) -> str:
    return f"{created_at.isoformat()}|{message_id}"


def _readable_lines(user_texts: Iterable[str]) -> list[str]:
    """The user's lines a pass reads. One that only says when ("6pm", "tomorrow at 6")
    answers a reminder's or a plan's question and says nothing about them: read alone,
    "6pm" became "User works or starts their day at 18:00" (2026-11-06)."""
    from app.modules import todos

    lines: list[str] = []
    for raw in user_texts:
        cleaned = memory_extract_user_text(raw)
        if cleaned and not todos.is_only_a_when(cleaned):
            lines.append(cleaned)
    return lines


def format_user_memory_transcript(user_texts: list[str]) -> str:
    """The user's lines for the model, one ``User:`` line each."""
    return "\n".join(f"User: {line}" for line in _readable_lines(user_texts))


def source_lines(rows: Iterable[tuple[UUID | None, str]]) -> tuple[SourceLine, ...]:
    """The lines a pass read with the message each came from: what a fact's quote is
    checked against, and where the fact's "From" link points (``grounding``)."""
    return tuple(
        SourceLine(text=line, message_id=message_id)
        for message_id, raw in rows
        for line in _readable_lines([raw])
    )


def answering_lines(rows: Iterable[tuple[UUID | None, str, str]]) -> list[SourceLine]:
    """The user lines of ``(message id, role, text)`` rows, oldest first, each with the
    assistant message just before it: "34" answers the "How old are you?" before it."""
    lines: list[SourceLine] = []
    asked = ""
    for message_id, role, content in rows:
        if role == "assistant":
            asked = content
        elif role == "user":
            lines.extend(
                replace(line, asked=asked) for line in source_lines([(message_id, content)])
            )
            asked = ""
    return lines


def _sources(
    rows: Sequence[Message], window: Sequence[Message], context: Sequence[tuple[str, str]] = ()
) -> tuple[SourceLine, ...]:
    """The user rows' lines, each with the reply just before it: the last message of
    ``context`` (the chat before them) for the first, the reply between it and the row
    before, found in ``window`` (the messages before the last row), for the rest. A pass
    that lagged reads "34" with the "How old are you?" it answers, and a row that gives no
    line ("6pm") still ends the question before it."""
    said = [(row, "user") for row in rows]
    replies = [reply for reply in _after_first(rows, window) if reply.role == "assistant"]
    if replies:
        said = sorted(
            said + [(reply, "assistant") for reply in replies],
            key=lambda pair: (pair[0].created_at, pair[0].id),
        )
    return lines_after(context, [(message.id, role, message.content) for message, role in said])


def _after_first(rows: Sequence[Message], window: Sequence[Message]) -> list[Message]:
    """The messages of ``window`` after the first row: those between the rows."""
    if len(rows) < 2:
        return []
    first = (rows[0].created_at, rows[0].id)
    return [message for message in window if (message.created_at, message.id) > first]


def _before_first(rows: Sequence[Message], window: Sequence[Message]) -> list[Message]:
    """The messages of ``window`` before the first row: the chat the rows go on from."""
    if len(rows) < 2:
        return list(window)
    first = (rows[0].created_at, rows[0].id)
    return [message for message in window if (message.created_at, message.id) < first]


def lines_after(
    context: Sequence[tuple[str, str]], said: Sequence[tuple[UUID | None, str, str]]
) -> tuple[SourceLine, ...]:
    """The user lines of ``said`` (oldest first), the first with the last message of
    ``context`` when it is the assistant's: the question it answers."""
    before: list[tuple[UUID | None, str, str]] = []
    if context and context[-1][0] == "assistant":
        before.append((None, "assistant", context[-1][1]))
    return tuple(answering_lines([*before, *said]))


def format_context(messages: Sequence[tuple[str, str]]) -> str:
    """The chat before the unread lines for the prompt: ``User:`` / ``Assistant:`` lines,
    each cut (a reply's question is usually at its end, so head and tail are kept)."""
    last_reply = max(
        (index for index, (role, _) in enumerate(messages) if role == "assistant"), default=-1
    )
    lines: list[str] = []
    for index, (role, raw) in enumerate(messages):
        if role not in ("user", "assistant"):
            continue
        room = (
            _CONTEXT_USER_CHARS
            if role == "user"
            else _CONTEXT_LAST_REPLY_CHARS
            if index == last_reply
            else _CONTEXT_REPLY_CHARS
        )
        text = " ".join(cap_text_head_tail(memory_extract_user_text(raw), room).split())
        if text:
            lines.append(f"{role.capitalize()}: {text}")
    return "\n".join(lines)


async def history_chat_transcript(
    session: AsyncSession,
    chat_id: UUID,
    *,
    newer_than: datetime | None,
) -> PassLines:
    """A past chat's most recent user lines, capped like a live pass.

    Lines written at or before ``newer_than`` (``history_rag.learned_after``:
    the user's last hand edit to memory, or its last turning on) are left out: reading them
    would undo that edit, or learn what was said while memory was off.
    """
    rows = await chat_history.user_lines_since(
        session, chat_id, newer_than=newer_than, limit=_MEMORY_EXTRACT_BACKLOG
    )
    # The replies between the rows: what a short line answers.
    window = await _messages_before(session, chat_id, rows, context=0) if len(rows) > 1 else []
    return PassLines(
        transcript=cap_text_head_tail(
            format_user_memory_transcript([row.content for row in rows]),
            _MEMORY_TRANSCRIPT_MAX_CHARS,
        ),
        sources=_sources(rows, window),
    )


async def expand_memory_extract_transcript(
    session: AsyncSession,
    *,
    user_id: UUID,
    chat_id: UUID,
    fallback_transcript: str,
    newer_than: datetime | None = None,
) -> PassLines:
    """The unread lines, and the cursor the caller stamps once the model pass succeeds.

    The fallback transcript (Redis or Neon down) has no messages to point at.

    ``newer_than`` is the user's last hand edit to memory or its last turning on
    (``history_rag.learned_after``): no line written before it is read, as in the
    history scan. A cursor gone (Redis lost it, or its 60 days ran out)
    read the chat's last lines again, and a fact the user had deleted came back (pre-launch
    review H4). A "forget …" done before its reply (``chat_command``) stamps the edit just
    before its own line, so that line is read and every line before it is not: the turn's
    own line was read whatever its age, and a "remember …" pass that gave way to a
    "forget that" read its line again and saved the fact back (pre-launch test S7).
    """
    after_created_at, after_id = await _read_cursor(user_id, chat_id)
    try:
        rows = await chat_history.user_lines_since(
            session,
            chat_id,
            after_created_at=after_created_at,
            after_id=after_id,
            newer_than=newer_than,
            limit=_MEMORY_EXTRACT_BACKLOG,
        )
    except (SQLAlchemyError, OSError):
        logger.debug("memory extract backlog list failed chat_id=%s", chat_id, exc_info=True)
        return _fallback_lines(fallback_transcript)

    if not rows:
        # Past a cursor, no rows means an earlier pass (another turn's job, or this
        # one's first try) already read every line: reading the payload's transcript
        # again would re-add a fact the user has since told memory to forget. After a
        # hand edit, none means the payload's line came before it.
        if after_created_at is not None or newer_than is not None:
            return PassLines(transcript="")
        return _fallback_lines(fallback_transcript)
    last = rows[-1]
    times = {row.id: row.created_at for row in rows}
    # One read: the chat before the unread lines and the replies between them.
    window = await _messages_before(session, chat_id, rows, context=_CONTEXT_MESSAGES)
    context = tuple(
        (message.role, message.content)
        for message in _before_first(rows, window)[-_CONTEXT_MESSAGES:]
    )
    return PassLines(
        context=context,
        transcript=cap_text_head_tail(
            format_user_memory_transcript([row.content for row in rows]),
            _MEMORY_TRANSCRIPT_MAX_CHARS,
        ),
        sources=tuple(
            replace(line, said_at=times[line.message_id]) if line.message_id in times else line
            for line in _sources(rows, window, context)
        ),
        cursor=format_extract_cursor(last.created_at, last.id),
    )


async def _messages_before(
    session: AsyncSession, chat_id: UUID, rows: Sequence[Message], *, context: int
) -> list[Message]:
    """The messages before the last unread row, oldest first: up to ``context`` before the
    first (earlier passes read them; they say what "forget that" or a one-word answer
    points at, and whether the lines go on with a story), and those between the rows."""
    try:
        return await chat_history.messages_before(
            session, chat_id, rows[-1], limit=context + 2 * (len(rows) - 1)
        )
    except (SQLAlchemyError, OSError):
        logger.debug("memory extract context read failed chat_id=%s", chat_id, exc_info=True)
        return []


def _fallback_lines(transcript: str) -> PassLines:
    """The job payload's transcript: its ``User:`` lines are what a quote is held to."""
    said: list[str] = []
    speaker = "user"
    # A line without a label goes on the speaker before it (a message of several lines);
    # a transcript with no labels at all is the user's own words.
    for line in transcript.splitlines():
        role, colon, rest = line.partition(":")
        if colon and role.strip().casefold() in ("user", "assistant"):
            speaker, line = role.strip().casefold(), rest
        if speaker == "user" and line.strip():
            said.append(line.strip())
    return PassLines(
        transcript=cap_text_head_tail(transcript, _MEMORY_TRANSCRIPT_MAX_CHARS),
        sources=source_lines((None, line) for line in said),
    )


async def _read_cursor(user_id: UUID, chat_id: UUID) -> tuple[datetime | None, UUID | None]:
    try:
        raw = await get_redis_client().get(_cursor_key(user_id, chat_id))
        if isinstance(raw, bytes):
            raw = raw.decode()
        return parse_extract_cursor(raw if isinstance(raw, str) else None)
    except REDIS_OR_DECODE_FAILURES:
        logger.debug("memory extract cursor read failed chat_id=%s", chat_id, exc_info=True)
        return None, None


async def stamp_extract_cursor(user_id: UUID, chat_id: UUID, cursor: str) -> None:
    try:
        await get_redis_client().set(
            _cursor_key(user_id, chat_id),
            cursor,
            ex=_CURSOR_TTL_SECONDS,
        )
    except REDIS_FAILURES:
        logger.debug("memory extract cursor write failed chat_id=%s", chat_id, exc_info=True)


async def note_failed_extract_pass(user_id: UUID, chat_id: UUID) -> bool:
    """Count a model failure for this chat. True when its lines should be skipped."""
    key = _failed_pass_key(user_id, chat_id)
    try:
        redis = get_redis_client()
        # One transaction: a crash between the two left a count that never expired.
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, _FAILED_PASS_TTL_SECONDS)
            failures = int((await pipe.execute())[0])
        if failures < FAILED_PASS_LIMIT:
            return False
        await redis.delete(key)
    except REDIS_OR_DECODE_FAILURES:
        # Without Redis the cursor cannot be kept either, so nothing is held back.
        logger.debug("memory extract failure count failed chat_id=%s", chat_id, exc_info=True)
    return True


async def clear_failed_extract_passes(user_id: UUID, chat_id: UUID) -> None:
    try:
        await get_redis_client().delete(_failed_pass_key(user_id, chat_id))
    except REDIS_FAILURES:
        logger.debug("memory extract failure reset failed chat_id=%s", chat_id, exc_info=True)
