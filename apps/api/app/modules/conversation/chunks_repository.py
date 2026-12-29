"""Message chunk repository for chat-history RAG retrieval."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, delete, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement

from app.core.vectors import stored_vector
from app.models.orm import Message, MessageChunk
from app.modules.conversation import messages_repository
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
    rows = [
        {
            "user_id": user_id,
            "message_id": message_id,
            "chat_id": chat_id,
            "role": role,
            "chunk_index": index,
            "text": text,
            "embedding": stored_vector(vec),
        }
        for message_id, chat_id, role, chunks in messages
        for index, text, vec in chunks
    ]
    if rows:
        # Two jobs of one user may index the same message at once, each finding none to delete:
        # the second keeps the first's chunks (94 failed writes in one replay, 2026-12-25).
        # Returning the ids, and a missing vector written as null, send the rows in one
        # statement, not one each.
        insert = pg_insert(MessageChunk).on_conflict_do_nothing().returning(MessageChunk.id)
        await session.execute(insert, rows, execution_options={"render_nulls": True})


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
    vectors: Select[Any],
    *,
    max_distance: float,
) -> None:
    """Drop the user's chunks within ``max_distance`` (cosine) of any of ``vectors``.

    ``vectors`` is a SQL select of one column (memory passes its facts' embeddings), read
    inside the statement and never loaded; a NULL deletes nothing. Every chunk of the user is
    compared, not only the window a search reads: a chat deleted later must not bring an older
    copy back into it. No commit.
    """
    # Every pair is compared, so each vector is unpacked once, to unit length: read from its
    # row for each pair, 60 facts against 2,000 chunks took six times as long.
    [vector] = vectors.subquery().c
    near = select(func.l2_normalize(vector).label("unit")).cte().prefix_with("MATERIALIZED")
    chunks = (
        select(MessageChunk.id, func.l2_normalize(MessageChunk.embedding).label("unit"))
        .where(MessageChunk.user_id == user_id, MessageChunk.embedding.isnot(None))
        .cte()
        .prefix_with("MATERIALIZED")
    )
    # ``<#>`` is the negative inner product: for unit vectors, cosine distance less one.
    close = exists().where(chunks.c.unit.op("<#>")(near.c.unit) <= max_distance - 1.0)
    await session.execute(
        delete(MessageChunk).where(MessageChunk.id.in_(select(chunks.c.id).where(close)))
    )


async def delete_mentioning_all(
    session: AsyncSession,
    user_id: UUID,
    any_of: list[list[str]],
    *,
    role: str,
    whole_words: bool = False,
) -> None:
    """Drop the user's ``role`` chunks whose text names every name of one of ``any_of``; no
    commit. ``whole_words``: each name only as whole words, its case kept ("React", never
    "reaction")."""

    def names_it(name: str) -> ColumnElement[bool]:
        if whole_words:
            # The plain search first: Postgres keeps 32 patterns ready, and past them it
            # compiles each one again for every row.
            return and_(
                func.strpos(MessageChunk.text, name) > 0,
                MessageChunk.text.regexp_match(_whole(name)),
            )
        return MessageChunk.text.icontains(name, autoescape=True)

    named = [and_(*map(names_it, names)) for names in any_of if names]
    if not named:
        return
    await session.execute(
        delete(MessageChunk).where(
            MessageChunk.user_id == user_id, MessageChunk.role == role, or_(*named)
        )
    )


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
    """Drop the chunks of the replies to these user messages; no commit."""
    if not message_ids:
        return
    asked = aliased(Message)
    chats = select(asked.chat_id).where(asked.id.in_(message_ids))
    replies = (
        select(Message.id)
        .where(Message.role == "assistant", Message.chat_id.in_(chats))
        .where(messages_repository.line_answered(Message.id).in_(message_ids))
    )
    await session.execute(
        delete(MessageChunk).where(
            MessageChunk.user_id == user_id, MessageChunk.message_id.in_(replies)
        )
    )


async def delete_all_for_user(session: AsyncSession, user_id: UUID) -> None:
    """Drop every chunk of the user's chat-history index; no commit."""
    await session.execute(delete(MessageChunk).where(MessageChunk.user_id == user_id))
