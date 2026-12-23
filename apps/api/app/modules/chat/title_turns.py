"""Which exchange names a chat: its first with a subject, however many greetings came first.

Small talk the server reads by its structure (``titles.names_nothing``: "hi", "thanks")
queues no title, so the turn with a subject after it names the chat, typed or saved
without a stream (a picture, a photo lookup); the history page's backfill and the phone's
title wait read the chat's rows by the same rule.
"""

import logging
from collections.abc import Collection, Sequence
from itertools import pairwise
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import jobs
from app.core.db import SessionLocal
from app.core.log_text import log_safe
from app.models.orm import Message
from app.modules.chat import title_placeholder
from app.modules.chat.titles import names_nothing, title_job_payload
from app.modules.conversation import history as conversation_history

_logger = logging.getLogger(__name__)


def first_title_due(chat_title: str | None, earlier: Sequence[Message]) -> bool:
    """Whether a turn's exchange is the one that names the chat: it has no title, and no
    earlier complete exchange with a subject (``first_title_exchange``) named it already.
    Greetings before it do not count. One rule for a streamed turn (``prepare``), a line
    answered again (``stream_entry``) and one saved without a stream
    (``post_turn.finish_turn``: a picture, a photo lookup)."""
    return chat_title is None and first_title_exchange(earlier) is None


def _names_from(question: Message, answer: Message) -> bool:
    """A complete exchange with a subject: the user's line, not small talk, and its reply."""
    return (
        question.role == "user"
        and answer.role == "assistant"
        and bool(question.content.strip())
        and bool(answer.content.strip())
        and not names_nothing(question.content)
    )


def first_title_exchange(messages: Sequence[Message]) -> tuple[Message, Message] | None:
    """Use the same complete exchange on live turns and backfill. A stopped question
    with no reply must never be coupled to the next question's answer."""
    return next(
        (
            (question, answer)
            for question, answer in pairwise(messages)
            if _names_from(question, answer)
        ),
        None,
    )


# The rows a turn saved without a stream reads for ``first_title_due``: a streamed turn's
# prompt window holds no more.
TITLE_HISTORY_ROWS = 40


async def first_title_due_in_chat(chat_id: UUID, user_id: UUID, *, turn: Collection[UUID]) -> bool:
    """``first_title_due`` for a turn already saved (a picture, a photo lookup after "hi"):
    the chat's title and the rows before this turn, in one short read. Best-effort: a
    failed read names nothing (the history page's backfill still may)."""
    try:
        async with SessionLocal() as session:
            chat = await conversation_history.get_chat(session, chat_id, user_id)
            # A titled chat needs no title: its rows are never read.
            if chat is None or chat.title is not None:
                return False
            rows = await conversation_history.recent_messages(
                session, chat_id, limit=TITLE_HISTORY_ROWS
            )
    except Exception:
        _logger.warning("Title rule read failed chat_id=%s", log_safe(chat_id), exc_info=True)
        return False
    for index, row in enumerate(rows):
        if row.id in turn:
            return first_title_due(None, rows[:index])
    return False


async def _catch_up_exchange(
    session: AsyncSession,
    chat_id: UUID,
    before: str | None,
) -> tuple[Message, Message] | None:
    """Scan backwards until a candidate has a proven predecessor, keeping one page.
    A question and its reply can straddle the page boundary."""
    page = await conversation_history.recent_messages(session, chat_id, limit=TITLE_HISTORY_ROWS)
    boundary: list[Message] = []
    candidate = None
    while page:
        for answer, question in pairwise(reversed(page + boundary)):
            if not _names_from(question, answer):
                continue
            if before is not None:
                if str(answer.id) == before:
                    before = None
                continue
            if candidate is not None:
                return candidate
            candidate = (question, answer)
        if len(page) < TITLE_HISTORY_ROWS:
            break
        boundary = page[:1]
        page = await conversation_history.messages_before(
            session, chat_id, page[0], limit=TITLE_HISTORY_ROWS
        )
    return None


async def catch_up_placeholder(
    redis: Redis,
    chat_id: UUID,
    user_id: UUID,
    *,
    locale: str | None,
    before: str | None = None,
) -> bool:
    """The first title job, done, left a placeholder ("Ayúdame con mi tarea" named Greeting)
    after the next turn, with a subject, had already finished: that turn read no note and asked
    for no new name. The newest such exchange is asked for now; one that names nothing again
    spends a try and asks for the next older one (``before``, its answer), one at a time, so
    the newest subject names the chat and no two asks race. Each exchange is asked once,
    whoever asks first (``title_placeholder.claim_ask``); one its own turn asked already ends
    the catch-up, that newer ask owning the name. Best-effort: the next turn with a subject
    still asks."""
    try:
        placeholder = await title_placeholder.placeholder_title(redis, chat_id)
        if placeholder is None:
            return False
        async with SessionLocal() as session:
            chat = await conversation_history.get_chat(session, chat_id, user_id)
            # Renamed, or named since: the placeholder is no longer the chat's.
            if chat is None or chat.title != placeholder:
                return False
            exchange = await _catch_up_exchange(session, chat_id, before)
        if exchange is None:
            return False
        question, answer = exchange
        if await title_placeholder.was_asked(redis, chat_id, str(answer.id)):
            return True
        payload = title_job_payload(
            chat_id=chat_id,
            user_id=user_id,
            user_message=question.content,
            assistant_message=answer.content,
            locale=locale,
        )
        await jobs.enqueue(
            redis,
            "topic",
            {**payload, "replaces": placeholder, "turn": str(answer.id), "catch_up": "1"},
            dedupe_key=title_placeholder.retitle_job_key(chat_id, str(answer.id)),
        )
        return True
    except Exception:
        _logger.warning("Title catch-up failed chat_id=%s", log_safe(chat_id), exc_info=True)
        return False
