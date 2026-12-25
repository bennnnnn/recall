"""What chat and the other modules read of a user's chats and messages.

Conversation owns the chats, messages and message chunks (code-health audit ARCH-08;
structure ticket ST-03): their repositories sit in this module and stay private. Chat,
images, live talk, to-dos, memory, attachments and the account read through these
operations and write through ``service``; a turn chat did not stream saves through
``turn_record``, and memory forgets past snippets through ``history_rag``.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import date, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Chat, Message
from app.modules.conversation import chats_repository as _chats
from app.modules.conversation import messages_repository as _messages
from app.modules.conversation.pins import MAX_PINNED_CHATS


async def client_messages(
    session: AsyncSession, user_id: UUID, chat_id: UUID, client_id: UUID
) -> list[Message]:
    return await _messages.by_client_id(session, user_id, chat_id, client_id)


async def get_chat(session: AsyncSession, chat_id: UUID, user_id: UUID) -> Chat | None:
    """The user's chat, or None when it is not theirs or is gone."""
    return await _chats.get_by_id(session, chat_id, user_id)


async def recent_messages(session: AsyncSession, chat_id: UUID, *, limit: int) -> list[Message]:
    """The chat's last ``limit`` messages, oldest first."""
    return await _messages.list_recent(session, chat_id, limit=limit)


async def replies_with(
    session: AsyncSession,
    chat_id: UUID,
    needle: str,
    *,
    limit: int,
    scan: int,
    exclude: Collection[UUID] = (),
) -> list[str]:
    """The text of the chat's last ``limit`` replies that hold ``needle``, oldest first, among
    its last ``scan`` replies, the ``exclude`` ones left out."""
    return await _messages.list_assistant_containing(
        session, chat_id, needle, limit=limit, scan=scan, exclude=exclude
    )


async def last_user_message(session: AsyncSession, chat_id: UUID) -> Message | None:
    """The chat's latest message from the user."""
    return await _messages.get_last_user(session, chat_id)


async def message_in_chat(session: AsyncSession, message_id: UUID, chat_id: UUID) -> Message | None:
    """The message, when it belongs to this chat."""
    return await _messages.get_by_id(session, message_id, chat_id)


async def message_to_rewrite(
    session: AsyncSession, message_id: UUID, chat_id: UUID
) -> Message | None:
    """The message in this chat for a writer that rewrites its text from this read: under
    its row lock until the commit, so a write that landed first (a late photo put above a
    reply) is kept, not overwritten."""
    return await _messages.get_by_id(session, message_id, chat_id, for_update=True)


async def message_for_user(
    session: AsyncSession, message_id: UUID, user_id: UUID, *, for_update: bool = False
) -> Message | None:
    """The message, when it is in one of the user's chats; ``for_update`` as
    ``message_to_rewrite``."""
    return await _messages.get_for_user(session, message_id, user_id, for_update=for_update)


async def user_lines_since(
    session: AsyncSession,
    chat_id: UUID,
    *,
    after_created_at: datetime | None = None,
    after_id: UUID | None = None,
    newer_than: datetime | None = None,
    limit: int = 20,
) -> list[Message]:
    """The user's messages after an extract cursor, oldest first (memory's backlog);
    none written at or before ``newer_than``."""
    return await _messages.list_user_contents_since(
        session,
        chat_id,
        after_created_at=after_created_at,
        after_id=after_id,
        newer_than=newer_than,
        limit=limit,
    )


async def messages_before(
    session: AsyncSession, chat_id: UUID, message: Message, *, limit: int
) -> list[Message]:
    """Up to ``limit`` messages just before ``message``, oldest first."""
    return await _messages.list_before(
        session,
        chat_id,
        before_created_at=message.created_at,
        before_id=message.id,
        limit=limit,
    )


async def count_before(session: AsyncSession, chat_id: UUID, message: Message) -> int:
    """How many messages come before ``message``: its offset in the chat."""
    return await _messages.count_before(
        session, chat_id, before_created_at=message.created_at, before_id=message.id
    )


async def chats_for_export(session: AsyncSession, user_id: UUID, *, limit: int) -> list[Chat]:
    """The user's chats, archived ones too, each with its summary (the data export)."""
    return await _chats.list_for_user(
        session, user_id, limit=limit, include_archived=True, with_summary=True
    )


async def messages_page(
    session: AsyncSession, chat_id: UUID, *, offset: int, limit: int
) -> list[Message]:
    """An oldest-first slice of the chat's messages (the export pages through them)."""
    return await _messages.list_range(session, chat_id, offset=offset, limit=limit)


async def messages_for_export(
    session: AsyncSession, chat_id: UUID, *, after: tuple[datetime, UUID] | None, limit: int
) -> list[Message]:
    """The chat's messages after the ``(created_at, id)`` key of the last one read, oldest
    first (the export pages by key, so a message deleted meanwhile skips no other)."""
    return await _messages.list_after_key(session, chat_id, after=after, limit=limit)


def forget_user_chats(user_id: UUID) -> None:
    """Drop the user's chats this process remembers (the account is being deleted)."""
    _chats.forget_user_chats(user_id)


def peek_recent_chat(chat_id: UUID, user_id: UUID) -> Chat | None:
    """The chat as this process last read it, without a query; None when not remembered."""
    return _chats.peek_recent_chat(chat_id, user_id)


async def latest_chat(session: AsyncSession, user_id: UUID) -> Chat | None:
    """The user's unarchived chat that saw a turn last (list columns only)."""
    return await _chats.get_latest_active(session, user_id)


async def message_by_id(session: AsyncSession, message_id: UUID) -> Message | None:
    """The message, whoever's chat it is in: for a caller that holds only its id."""
    return await _messages.get(session, message_id)


async def pinned_chats(session: AsyncSession, user_id: UUID) -> list[Chat]:
    """The user's pinned chats (the drawer's top)."""
    return await _chats.list_pinned(session, user_id, limit=MAX_PINNED_CHATS)


async def recent_chats_page(
    session: AsyncSession, user_id: UUID, *, limit: int, cursor: str | None = None
) -> tuple[list[Chat], str | None]:
    """A page of the user's unarchived chats, newest activity first, and the next cursor."""
    return await _chats.list_recent_page(session, user_id, limit=limit, cursor=cursor)


async def archived_chats_page(
    session: AsyncSession, user_id: UUID, *, limit: int, cursor: str | None = None
) -> tuple[list[Chat], str | None]:
    """A page of the user's archived chats, and the next cursor."""
    return await _chats.list_archived_page(session, user_id, limit=limit, cursor=cursor)


async def chats_by_day(
    session: AsyncSession, user_id: UUID, *, start: datetime, end: datetime, zone: str
) -> list[tuple[date, Chat]]:
    """The chats on each day from ``start`` to ``end`` that the user wrote in, or that the
    drawer files under it, newest first."""
    return await _chats.list_by_day(session, user_id, start=start, end=end, zone=zone)


def chats_by_recency(
    chats: list[Chat], *, user_timezone: str | None = None, now: datetime | None = None
) -> dict[str, list[Chat]]:
    """The chats in the drawer's day groups (today, yesterday, …) in the user's zone."""
    return _chats.group_by_recency(chats, user_timezone=user_timezone, now=now)


async def has_messages(session: AsyncSession, chat_id: UUID) -> bool:
    """Whether the chat holds any message."""
    return await _messages.chat_has_messages(session, chat_id)


async def message_count(session: AsyncSession, chat_id: UUID) -> int:
    """How many messages the chat holds."""
    return await _messages.count_for_chat(session, chat_id)


async def messages_page_before(
    session: AsyncSession, chat_id: UUID, *, limit: int, before_id: UUID | None = None
) -> tuple[list[Message], bool]:
    """A page of messages before ``before_id`` (the newest page without it), oldest
    first, and whether older ones remain."""
    return await _messages.list_page(session, chat_id, limit=limit, before_id=before_id)


async def messages_after(
    session: AsyncSession, chat_id: UUID, *, limit: int, after_id: UUID
) -> tuple[list[Message], bool]:
    """A page of messages after ``after_id``, oldest first, and whether newer ones remain."""
    return await _messages.list_after(session, chat_id, limit=limit, after_id=after_id)


async def messages_around(
    session: AsyncSession, chat_id: UUID, *, limit: int, around_id: UUID
) -> tuple[list[Message], bool, bool]:
    """A page with ``around_id`` in its middle, and whether older and newer ones remain."""
    return await _messages.list_around(session, chat_id, limit=limit, around_id=around_id)


async def reply_ids_since(session: AsyncSession, user_id: UUID, *, since: datetime) -> list[UUID]:
    """The ids of the user's assistant messages written since ``since``."""
    return await _messages.list_assistant_ids_since(session, user_id, since=since)
