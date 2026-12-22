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

from app.core.db import SessionLocal
from app.core.log_text import log_safe
from app.models.orm import Message
from app.modules.chat.titles import names_nothing
from app.modules.conversation import history as conversation_history

_logger = logging.getLogger(__name__)


def names_something(messages: Sequence[Message]) -> bool:
    """Whether any of the user's lines may name the chat: one that is not small talk."""
    return any(m.role == "user" and not names_nothing(m.content) for m in messages)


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
        _logger.warning("Title rule read failed chat_id=%s", log_safe(chat_id), exc_info=True)
        return False
    return first_title_due(title, [row for row in rows if row.id not in turn])
