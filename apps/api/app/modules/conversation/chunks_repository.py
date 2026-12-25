"""Message chunk repository for chat-history RAG retrieval."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement

from app.core.vectors import stored_vector
from app.models.orm import Message, MessageChunk
from app.repositories.vector_window import nearest_in_window


async def has_chunks_for_user(session: AsyncSession, user_id: UUID) -> bool:
    result = await session.execute(
        select(MessageChunk.id)
        .where(MessageChunk.user_id == user_id, MessageChunk.embedding.isnot(None))
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def indexed_message_ids(
    session: AsyncSession,
    user_id: UUID,
    message_ids: list[UUID],
) -> set[UUID]:
    if not message_ids:
        return set()
    # Only embedded rows count: one with no vector is never found by search.
    result = await session.execute(
        select(MessageChunk.message_id).where(
            MessageChunk.user_id == user_id,
            MessageChunk.message_id.in_(message_ids),
            MessageChunk.embedding.isnot(None),
        )
    )
    return {row[0] for row in result.all()}


async def replace_chunks_of_messages(
    session: AsyncSession,
    *,
    user_id: UUID,
    messages: list[tuple[UUID, UUID, str, list[tuple[int, str, list[float] | None]]]],
) -> None:
    """Replace the stored chunks of each message, uncommitted: one delete and one insert
    however many messages (a turn indexes two).

    ``messages``: (message id, chat id, role, its chunks) each; a chunk is (index, text,
    vector), and a vector that is not ``core.vectors.EMBEDDING_DIM`` long is stored as none
    (``core.vectors.stored_vector``).
    """
    if not messages:
        return
    await session.execute(
        delete(MessageChunk).where(MessageChunk.message_id.in_([m[0] for m in messages]))
    )
    session.add_all(
        MessageChunk(
            user_id=user_id,
            message_id=message_id,
            chat_id=chat_id,
            role=role,
            chunk_index=index,
            text=text,
            embedding=stored_vector(vec),
        )
        for message_id, chat_id, role, chunks in messages
        for index, text, vec in chunks
    )
    await session.flush()


async def prune_beyond_window(session: AsyncSession, user_id: UUID, *, window: int) -> None:
    """Delete the user's chunks older than their newest ``window``: no search reads them.

    Every turn stores up to a dozen chunks (a 1536-dim vector each, about 7 KB with its
    text), ten times the size of the messages themselves, and a search ranks only the
    newest ``window``. Kept with their chat, a user's older chunks grew for ever.
    """
    older = (
        select(MessageChunk.id)
        .where(MessageChunk.user_id == user_id)
        .order_by(MessageChunk.created_at.desc())
        .offset(window)
    )
    await session.execute(delete(MessageChunk).where(MessageChunk.id.in_(older)))


async def search_semantic(
    session: AsyncSession,
    user_id: UUID,
    query_embedding: list[float],
    *,
    window: int,
    exclude_message_ids: set[UUID] | None = None,
    exclude_chat_id: UUID | None = None,
    limit: int = 6,
    max_distance: float | None = None,
    since: datetime | None = None,
) -> list[MessageChunk]:
    """The ``limit`` chunks nearest ``query_embedding`` among the user's newest ``window``
    (those said at or after ``since``, when given).

    A user keeps only their newest ``window`` chunks (``prune_beyond_window`` deletes the
    rest as new ones are stored), and a search ranks them exactly
    (``repositories.vector_window``).
    """
    filters: list[ColumnElement[bool]] = [MessageChunk.user_id == user_id]
    if since is not None:
        filters.append(MessageChunk.created_at >= since)
    if exclude_message_ids:
        filters.append(MessageChunk.message_id.notin_(exclude_message_ids))
    if exclude_chat_id is not None:
        filters.append(MessageChunk.chat_id != exclude_chat_id)
    return await nearest_in_window(
        session,
        MessageChunk,
        query_embedding,
        filters=filters,
        window=window,
        limit=limit,
        max_distance=max_distance,
    )


async def delete_near(
    session: AsyncSession,
    user_id: UUID,
    vector: ColumnElement[Any],
    *,
    max_distance: float,
) -> None:
    """Drop the user's chunks within ``max_distance`` (cosine) of ``vector``.

    ``vector`` is a SQL expression (memory passes its fact's embedding as a subquery),
    read inside the statement and never loaded; a NULL deletes nothing. Every chunk of
    the user is compared, not only the window a search reads: a chat deleted later must
    not bring an older copy back into it. No commit.
    """
    await session.execute(
        delete(MessageChunk).where(
            MessageChunk.user_id == user_id,
            MessageChunk.embedding.isnot(None),
            MessageChunk.embedding.cosine_distance(vector) <= max_distance,
        )
    )


async def messages_holding(
    session: AsyncSession, user_id: UUID, words: str, *, role: str
) -> list[UUID]:
    """The user's ``role`` messages with a chunk that holds ``words``."""
    found = await session.scalars(
        select(MessageChunk.message_id)
        .where(MessageChunk.user_id == user_id, MessageChunk.role == role)
        .where(MessageChunk.text.icontains(words, autoescape=True))
        .distinct()
    )
    return list(found)


async def delete_mentioning_all(
    session: AsyncSession,
    user_id: UUID,
    names: list[str],
    *,
    role: str,
    whole_words: bool = False,
) -> None:
    """Drop the user's ``role`` chunks whose text names every one of ``names``; no commit.
    ``whole_words``: each name only as whole words, its case kept ("React", never
    "reaction")."""
    if not names:
        return
    filters = [MessageChunk.user_id == user_id, MessageChunk.role == role]
    if whole_words:
        filters.extend(MessageChunk.text.regexp_match(_whole(name)) for name in names)
    else:
        filters.extend(MessageChunk.text.icontains(name, autoescape=True) for name in names)
    await session.execute(delete(MessageChunk).where(*filters))


def _whole(name: str) -> str:
    """``name`` as a whole word, its case kept: a word edge only beside a word character
    ("C++" ends on "+", which no edge follows), and "python" in prose is not "Python"."""
    start = r"\m" if name[:1].isalnum() or name[:1] == "_" else ""
    end = r"\M" if name[-1:].isalnum() or name[-1:] == "_" else ""
    return f"{start}{re.escape(name)}{end}"


async def delete_of_messages(session: AsyncSession, user_id: UUID, message_ids: list[UUID]) -> None:
    """Drop the user's chunks of these messages; no commit."""
    if not message_ids:
        return
    await session.execute(
        delete(MessageChunk).where(
            MessageChunk.user_id == user_id, MessageChunk.message_id.in_(message_ids)
        )
    )


async def delete_of_replies_to(
    session: AsyncSession, user_id: UUID, message_ids: list[UUID]
) -> None:
    """Drop the chunks of the replies to these user messages, each reply being to the last
    user message before it; no commit."""
    if not message_ids:
        return
    reply, asked = aliased(Message), aliased(Message)
    answered = (
        select(asked.id)
        .where(asked.chat_id == reply.chat_id, asked.role == "user")
        .where(tuple_(asked.created_at, asked.id) < tuple_(reply.created_at, reply.id))
        .order_by(asked.created_at.desc(), asked.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    chats = select(Message.chat_id).where(Message.id.in_(message_ids))
    replies = (
        select(reply.id)
        .where(reply.role == "assistant", reply.chat_id.in_(chats))
        .where(answered.in_(message_ids))
    )
    await session.execute(
        delete(MessageChunk).where(
            MessageChunk.user_id == user_id, MessageChunk.message_id.in_(replies)
        )
    )


async def delete_all_for_user(session: AsyncSession, user_id: UUID) -> None:
    """Drop every chunk of the user's chat-history index; no commit."""
    await session.execute(delete(MessageChunk).where(MessageChunk.user_id == user_id))
