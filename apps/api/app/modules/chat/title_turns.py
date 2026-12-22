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

from app.core import jobs
from app.core.db import SessionLocal
from app.models.orm import Message
from app.modules.chat import title_placeholder
from app.modules.chat.titles import names_nothing, title_job_payload
from app.modules.conversation import history as conversation_history

_logger = logging.getLogger(__name__)


def first_title_due(chat_title: str | None, earlier: Sequence[Message]) -> bool:
    """Whether a turn's exchange is the one that names the chat: it has no title, and no
    earlier complete exchange with a subject (``first_title_exchange``) named it already.
    Greetings before it do not count. One rule for a streamed turn (``prepare``) and one
    saved without a stream (``post_turn.finish_turn``: a picture, a photo lookup)."""
    return chat_title is None and first_title_exchange(earlier) is None


def first_title_exchange(messages: Sequence[Message]) -> tuple[Message, Message] | None:
    """Use the same complete exchange on live turns and backfill. A stopped question
    with no reply must never be coupled to the next question's answer."""
    for question, answer in pairwise(messages):
        if (
            question.role == "user"
            and answer.role == "assistant"
            and question.content.strip()
            and answer.content.strip()
            and not names_nothing(question.content)
        ):
            return question, answer
    return None


# The rows a turn saved without a stream reads for ``first_title_due``: a streamed turn's
# prompt window holds no more.
_TITLE_HISTORY_ROWS = 40


async def first_title_due_in_chat(chat_id: UUID, user_id: UUID, *, turn: Collection[UUID]) -> bool:
    """``first_title_due`` for a turn already saved (a picture, a photo lookup after "hi"):
    the chat's title and its rows but ``turn``'s own, in one short read. Best-effort: a
    failed read names nothing (the history page's backfill still may)."""
    try:
        async with SessionLocal() as session:
            chat = await conversation_history.get_chat(session, chat_id, user_id)
            if chat is None:
                return False
            title = chat.title
            rows = await conversation_history.recent_messages(
                session, chat_id, limit=_TITLE_HISTORY_ROWS
            )
    except Exception:
        _logger.warning("Could not read recent exchanges for the title rule")
        return False
    return first_title_due(title, [row for row in rows if row.id not in turn])


async def catch_up_placeholder(
    redis: Redis, chat_id: UUID, user_id: UUID, locale: str | None
) -> None:
    """A later turn may have committed before the first job left its placeholder note.
    Check after publication, using the same per-reply key as normal post-turn work.
    Turns committed after this read see the note themselves."""
    placeholder = await title_placeholder.placeholder_title(redis, chat_id)
    if not placeholder:
        return
    try:
        async with SessionLocal() as session:
            chat = await conversation_history.get_chat(session, chat_id, user_id)
            if not chat or chat.title != placeholder:
                return
            rows = await conversation_history.recent_messages(
                session, chat_id, limit=_TITLE_HISTORY_ROWS
            )
            first = first_title_exchange(rows)
            if not first:
                return
            following = first_title_exchange(rows[rows.index(first[1]) + 1 :])
            if not following:
                return
            question, answer = following
            key = title_placeholder.retitle_job_key(chat_id, str(answer.id))
            payload = title_job_payload(
                chat_id=chat_id,
                user_id=user_id,
                user_message=question.content,
                assistant_message=answer.content,
                locale=locale,
            )
        await jobs.enqueue(redis, "topic", {**payload, "replaces": placeholder}, dedupe_key=key)
    except Exception:
        _logger.warning("Could not check for a later subject after a placeholder title")
