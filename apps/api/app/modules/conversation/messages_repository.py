from collections.abc import Collection, Sequence
from contextvars import ContextVar
from datetime import datetime
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, exists, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased

from app.models.orm import Message
from app.repositories.keyset import InvalidCursorError

# The producer task and its child writes (including photo and image intercepts) inherit
# the same identity. Scope it to the account and chat even inside that task.
turn_identity: ContextVar[tuple[UUID, UUID, UUID] | None] = ContextVar(
    "turn_identity", default=None
)


async def by_client_id(
    session: AsyncSession, user_id: UUID, chat_id: UUID, client_id: UUID
) -> list[Message]:
    rows = await session.scalars(
        select(Message)
        .where(
            Message.chat_id == chat_id,
            Message.user_id == user_id,
            Message.client_message_id == client_id,
        )
        .order_by(Message.created_at, Message.id)
    )
    return list(rows)


class _AnchorKey(NamedTuple):
    """A page anchor's sort key: what a page needs of it, not its body."""

    created_at: datetime
    id: UUID


async def create(
    session: AsyncSession,
    *,
    chat_id: UUID,
    user_id: UUID,
    role: str,
    content: str,
    model: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    commit: bool = True,
    message_id: UUID | None = None,
    completion: str | None = None,
) -> Message:
    message = Message(
        chat_id=chat_id,
        user_id=user_id,
        role=role,
        content=content,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        completion=completion,
    )
    identity = turn_identity.get()
    if identity and identity[:2] == (user_id, chat_id):
        message.client_message_id = identity[2]
    if message_id is not None:
        message.id = message_id
    session.add(message)
    if commit:
        await session.commit()
        await session.refresh(message)
    else:
        await session.flush()
    return message


async def list_recent(
    session: AsyncSession,
    chat_id: UUID,
    *,
    limit: int,
) -> list[Message]:
    result = await session.execute(
        select(Message)
        .where(Message.chat_id == chat_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit)
    )
    messages = list(result.scalars().all())
    messages.reverse()
    return messages


async def list_assistant_containing(
    session: AsyncSession,
    chat_id: UUID,
    needle: str,
    *,
    limit: int,
    scan: int,
    exclude: Collection[UUID] = (),
) -> list[str]:
    """The text of the chat's newest ``limit`` replies holding ``needle``, oldest first, among
    its newest ``scan`` replies: a long chat's whole history is not searched on every turn.
    ``exclude``: replies left out, a reply being regenerated (still stored while it is redone)."""
    rows = select(Message.content, Message.created_at, Message.id).where(
        Message.chat_id == chat_id, Message.role == "assistant"
    )
    if exclude:
        rows = rows.where(Message.id.notin_(list(exclude)))
    newest = rows.order_by(Message.created_at.desc(), Message.id.desc()).limit(scan).subquery()
    result = await session.execute(
        select(newest.c.content)
        .where(newest.c.content.contains(needle, autoescape=True))
        .order_by(newest.c.created_at.desc(), newest.c.id.desc())
        .limit(limit)
    )
    return [content for content in reversed(result.scalars().all()) if isinstance(content, str)]


async def list_user_contents_since(
    session: AsyncSession,
    chat_id: UUID,
    *,
    after_created_at: datetime | None = None,
    after_id: UUID | None = None,
    newer_than: datetime | None = None,
    limit: int = 20,
) -> list[Message]:
    """User messages in a chat after an extract cursor, oldest first.

    With no cursor, returns the most recent ``limit`` user lines (still oldest
    first) so a first pass or Redis miss still covers skipped turns.
    ``newer_than`` leaves out every line written at or before that time.
    """
    page_size = max(limit, 1)
    scope = [Message.chat_id == chat_id, Message.role == "user"]
    if newer_than is not None:
        scope.append(Message.created_at > newer_than)
    if after_created_at is not None and after_id is not None:
        result = await session.execute(
            select(Message)
            .where(
                *scope,
                or_(
                    Message.created_at > after_created_at,
                    and_(
                        Message.created_at == after_created_at,
                        Message.id > after_id,
                    ),
                ),
            )
            .order_by(Message.created_at.asc(), Message.id.asc())
            .limit(page_size)
        )
        return list(result.scalars().all())
    result = await session.execute(
        select(Message)
        .where(*scope)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(page_size)
    )
    rows = list(result.scalars().all())
    rows.reverse()
    return rows


async def list_page(
    session: AsyncSession,
    chat_id: UUID,
    *,
    limit: int,
    before_id: UUID | None = None,
) -> tuple[list[Message], bool]:
    """Return a chronological slice of messages (newest page or older-than cursor).

    A ``before_id`` that is not in the chat (a regenerate replaced that reply) raises
    ``InvalidCursorError``: an empty last page would tell the phone it reached the start.
    """
    anchor = await _anchor(session, chat_id, before_id) if before_id is not None else None
    return await _page_before(session, chat_id, limit=limit, anchor=anchor)


async def _page_before(
    session: AsyncSession, chat_id: UUID, *, limit: int, anchor: _AnchorKey | None
) -> tuple[list[Message], bool]:
    capped = max(1, min(limit, 200))
    statement = select(Message).where(Message.chat_id == chat_id)
    if anchor is not None:
        # Tuple cursor (created_at, id): same-timestamp rows stay stable across pages.
        statement = statement.where(
            or_(
                Message.created_at < anchor.created_at,
                and_(
                    Message.created_at == anchor.created_at,
                    Message.id < anchor.id,
                ),
            )
        )
    result = await session.execute(
        statement.order_by(Message.created_at.desc(), Message.id.desc()).limit(capped + 1)
    )
    rows = list(result.scalars().all())
    has_more = len(rows) > capped
    if has_more:
        rows = rows[:capped]
    rows.reverse()
    return rows, has_more


async def _anchor(session: AsyncSession, chat_id: UUID, message_id: UUID) -> _AnchorKey:
    """The anchor's sort key; ``InvalidCursorError`` when the chat no longer holds it."""
    result = await session.execute(
        select(Message.created_at, Message.id).where(
            Message.id == message_id, Message.chat_id == chat_id
        )
    )
    row = result.one_or_none()
    if row is None:
        raise InvalidCursorError()
    return _AnchorKey(created_at=row.created_at, id=row.id)


def _after(anchor: _AnchorKey, *, inclusive: bool = False) -> ColumnElement[bool]:
    """Rows after ``anchor`` in (created_at, id) order."""
    same_time = Message.id >= anchor.id if inclusive else Message.id > anchor.id
    return or_(
        Message.created_at > anchor.created_at,
        and_(Message.created_at == anchor.created_at, same_time),
    )


async def list_after(
    session: AsyncSession, chat_id: UUID, *, limit: int, after_id: UUID
) -> tuple[list[Message], bool]:
    """The ``limit`` messages after ``after_id``, oldest first, and whether more follow."""
    capped = max(1, min(limit, 200))
    anchor = await _anchor(session, chat_id, after_id)
    result = await session.execute(
        select(Message)
        .where(Message.chat_id == chat_id, _after(anchor))
        .order_by(Message.created_at.asc(), Message.id.asc())
        .limit(capped + 1)
    )
    rows = list(result.scalars().all())
    return rows[:capped], len(rows) > capped


async def list_around(
    session: AsyncSession, chat_id: UUID, *, limit: int, around_id: UUID
) -> tuple[list[Message], bool, bool]:
    """A window of ``limit`` messages with ``around_id`` in its middle, oldest first,
    whether older ones precede it and whether newer ones follow (code-health audit
    NET-18: a search hit deep in a chat was reached 40 messages at a time)."""
    capped = max(1, min(limit, 200))
    anchor = await _anchor(session, chat_id, around_id)
    older: list[Message] = []
    has_older = False
    if before := (capped - 1) // 2:
        older, has_older = await _page_before(session, chat_id, limit=before, anchor=anchor)
    # The anchor and what follows it fill the rest of the window.
    room = capped - len(older)
    result = await session.execute(
        select(Message)
        .where(Message.chat_id == chat_id, _after(anchor, inclusive=True))
        .order_by(Message.created_at.asc(), Message.id.asc())
        .limit(room + 1)
    )
    newer = list(result.scalars().all())
    return older + newer[:room], has_older, len(newer) > room


async def list_after_key(
    session: AsyncSession,
    chat_id: UUID,
    *,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[Message]:
    """Up to ``limit`` messages after the ``(created_at, id)`` key, oldest first.

    The export pages by the last row read: an offset skipped a message whenever an
    earlier one went away mid-export (a regenerate replaces a reply).
    """
    if limit <= 0:
        return []
    statement = select(Message).where(Message.chat_id == chat_id)
    if after is not None:
        statement = statement.where(_after(_AnchorKey(created_at=after[0], id=after[1])))
    result = await session.execute(
        statement.order_by(Message.created_at.asc(), Message.id.asc()).limit(limit)
    )
    return list(result.scalars().all())


async def list_range(
    session: AsyncSession,
    chat_id: UUID,
    *,
    offset: int,
    limit: int,
) -> list[Message]:
    """Oldest-first slice of a chat's messages — used by history compression.

    Ordered by ``(created_at, id)``: two messages created in the same millisecond come
    back in either order by time alone, and offset paging would then skip or repeat a
    row at a page boundary. The id is the tiebreaker every message query here uses.
    """
    if limit <= 0:
        return []
    result = await session.execute(
        select(Message)
        .where(Message.chat_id == chat_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .offset(offset)
        .limit(limit)
    )
    return list(result.scalars().all())


async def list_before(
    session: AsyncSession,
    chat_id: UUID,
    *,
    before_created_at: datetime,
    before_id: UUID,
    limit: int,
) -> list[Message]:
    """Up to ``limit`` messages strictly before a cursor, oldest first."""
    if limit <= 0:
        return []
    result = await session.execute(
        select(Message)
        .where(Message.chat_id == chat_id, _before(before_created_at, before_id))
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit)
    )
    rows = list(result.scalars().all())
    rows.reverse()
    return rows


async def count_before(
    session: AsyncSession, chat_id: UUID, *, before_created_at: datetime, before_id: UUID
) -> int:
    """How many messages come strictly before a cursor (``list_before``'s order)."""
    result = await session.execute(
        select(func.count())
        .select_from(Message)
        .where(Message.chat_id == chat_id, _before(before_created_at, before_id))
    )
    return result.scalar_one()


def _before(created_at: datetime, message_id: UUID) -> ColumnElement[bool]:
    return or_(
        Message.created_at < created_at,
        and_(Message.created_at == created_at, Message.id < message_id),
    )


async def get_last_user(session: AsyncSession, chat_id: UUID) -> Message | None:
    result = await session.execute(
        select(Message)
        .where(Message.chat_id == chat_id, Message.role == "user")
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def list_recent_for_user(
    session: AsyncSession,
    user_id: UUID,
    *,
    limit: int,
) -> list[Message]:
    """Newest messages across the user's chats (chat-history RAG backfill)."""
    result = await session.execute(
        select(Message)
        .where(Message.user_id == user_id, Message.role.in_(("user", "assistant")))
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def user_lines_matching(
    session: AsyncSession, user_id: UUID, any_of: list[list[str]], *, since: datetime | None = None
) -> list[tuple[UUID, str]]:
    """The user's own lines matching, in any case, every Postgres pattern of one of ``any_of``,
    with their text; those said ``since`` then only."""
    lines = (
        select(Message.id, Message.content)
        .where(Message.user_id == user_id, Message.role == "user")
        .where(
            or_(
                *(
                    and_(*(Message.content.regexp_match(pattern, flags="i") for pattern in every))
                    for every in any_of
                )
            )
        )
    )
    if since is not None:
        lines = lines.where(Message.created_at >= since)
    return list((await session.execute(lines)).tuples())


def line_answered[T](column: InstrumentedAttribute[T]) -> ColumnElement[T]:
    """``column`` of the user line a ``Message`` row answers: the one of its own turn (a picture
    made on another device can land between the two), else the last before it in its chat."""
    asked = aliased(Message)
    lines = select(getattr(asked, column.key)).where(
        asked.chat_id == Message.chat_id, asked.role == "user"
    )
    own_turn = lines.where(asked.client_message_id == Message.client_message_id).limit(1)
    before = (
        lines.where(tuple_(asked.created_at, asked.id) < tuple_(Message.created_at, Message.id))
        .order_by(asked.created_at.desc(), asked.id.desc())
        .limit(1)
    )
    # Two reads, each off an index: one sort by both read every earlier line of the chat.
    return func.coalesce(own_turn.scalar_subquery(), before.scalar_subquery())


async def said_times(session: AsyncSession, rows: Sequence[Message]) -> dict[UUID, datetime]:
    """When each of ``rows`` was said: a reply at the time of the line it answers."""
    answered = line_answered(Message.created_at)
    replies = [row.id for row in rows if row.role == "assistant"]
    said = {row.id: row.created_at for row in rows}
    if replies:
        found = await session.execute(select(Message.id, answered).where(Message.id.in_(replies)))
        said.update({reply: at for reply, at in found.tuples() if at is not None})
    return said


async def list_assistant_ids_since(
    session: AsyncSession,
    user_id: UUID,
    *,
    since: datetime,
) -> list[UUID]:
    """Ids of the user's replies created at or after ``since`` (account delete)."""
    result = await session.execute(
        select(Message.id).where(
            Message.user_id == user_id,
            Message.role == "assistant",
            Message.created_at >= since,
        )
    )
    return list(result.scalars().all())


def _for_rewrite(query: Select[Message], for_update: bool) -> Select[Message]:
    """``for_update``: the row locked until the caller's commit, and read afresh over what
    the session already holds. Every writer that rewrites a message's text from a read of it
    reads it so: a write that landed first (a late photo put above a reply) is kept, never
    overwritten by text read before it."""
    if not for_update:
        return query
    return query.with_for_update().execution_options(populate_existing=True)


async def get_by_id(
    session: AsyncSession, message_id: UUID, chat_id: UUID, *, for_update: bool = False
) -> Message | None:
    query = select(Message).where(Message.id == message_id, Message.chat_id == chat_id)
    result = await session.execute(_for_rewrite(query, for_update))
    return result.scalar_one_or_none()


async def get(session: AsyncSession, message_id: UUID) -> Message | None:
    return await session.get(Message, message_id)


async def get_for_user(
    session: AsyncSession, message_id: UUID, user_id: UUID, *, for_update: bool = False
) -> Message | None:
    query = select(Message).where(Message.id == message_id, Message.user_id == user_id)
    result = await session.execute(_for_rewrite(query, for_update))
    return result.scalar_one_or_none()


async def delete_message(session: AsyncSession, message: Message) -> None:
    await session.delete(message)
    await session.commit()


async def chat_has_messages(session: AsyncSession, chat_id: UUID) -> bool:
    """Whether the chat holds any message: stops at the first row, where a count reads all."""
    result = await session.execute(select(exists().where(Message.chat_id == chat_id)))
    return bool(result.scalar_one())


async def count_for_chat(session: AsyncSession, chat_id: UUID) -> int:
    result = await session.execute(
        select(func.count()).select_from(Message).where(Message.chat_id == chat_id)
    )
    return result.scalar_one()


async def update_content(
    session: AsyncSession,
    message: Message,
    content: str,
    *,
    commit: bool = True,
) -> Message:
    message.content = content
    if commit:
        await session.commit()
        await session.refresh(message)
    else:
        await session.flush()
    return message


async def put_above(
    session: AsyncSession, message_id: UUID, chat_id: UUID, lines: str
) -> str | None:
    """Put ``lines`` above the message's text, the row locked so no other write is lost;
    the new text, or None when the message is gone. Flushes, no commit."""
    message = await get_by_id(session, message_id, chat_id, for_update=True)
    if message is None:
        return None
    message.content = f"{lines}\n\n{message.content}".strip()
    await session.flush()
    return message.content


class RatedMessage(NamedTuple):
    """A message after ``set_feedback``, and its rating before the request."""

    message: Message
    previous: str | None


async def set_feedback(
    session: AsyncSession,
    message_id: UUID,
    chat_id: UUID,
    feedback: str | None,
    reasons: Sequence[str] | None = None,
    note: str | None = None,
) -> RatedMessage | None:
    # The row is locked, so of two requests at once (the thumb's and the sheet's Submit) the
    # second reads the rating the first saved: only one of them changes it.
    result = await session.execute(
        select(Message)
        .where(Message.id == message_id, Message.chat_id == chat_id)
        .with_for_update()
    )
    message = result.scalar_one_or_none()
    if message is None:
        return None
    previous = message.feedback
    if message.role != "assistant":
        # Only a reply is rated; the service turns this into a 422.
        return RatedMessage(message, previous)
    if feedback != "down":
        # Reasons and a note go only with a thumbs down; any other rating clears them.
        message.feedback_reasons = None
        message.feedback_note = None
    elif reasons or note or message.feedback != "down":
        # The sheet's Submit sends its whole answer: what it leaves out is none.
        message.feedback_reasons = list(reasons) if reasons else None
        message.feedback_note = note or None
    # A plain down on a reply already down keeps its reasons and note: the thumb's own PATCH
    # can land after the reasons sheet's Submit. An older app never sends it (its second tap
    # clears).
    message.feedback = feedback
    await session.commit()
    await session.refresh(message)
    return RatedMessage(message, previous)
