from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID

from sqlalchemy import case, delete, exists, func, or_, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import TodoItem
from app.modules.todos import write_log
from app.modules.todos.limits import TodoLimitError, ensure_room_for_open

DEFAULT_TOPIC = "General"
OPEN_CONTENT_DUE_UNIQUE = "uq_todo_open_content_due"
CLIENT_ID_UNIQUE = "uq_todo_user_client_id"


def is_open_content_due_conflict(exc: BaseException) -> bool:
    """True when INSERT/UPDATE hit the open dated (user, title, due) unique."""
    orig = getattr(exc, "orig", None)
    constraint = getattr(getattr(orig, "diag", None), "constraint_name", None)
    if constraint == OPEN_CONTENT_DUE_UNIQUE:
        return True
    blob = f"{exc} {orig if orig is not None else ''}".lower()
    return OPEN_CONTENT_DUE_UNIQUE in blob


def is_client_id_conflict(exc: BaseException) -> bool:
    """True when INSERT hit the (user, client id) unique: the create was made already."""
    orig = getattr(exc, "orig", None)
    constraint = getattr(getattr(orig, "diag", None), "constraint_name", None)
    if constraint == CLIENT_ID_UNIQUE:
        return True
    blob = f"{exc} {orig if orig is not None else ''}".lower()
    return CLIENT_ID_UNIQUE in blob


async def get_by_client_id(
    session: AsyncSession, user_id: UUID, client_id: UUID
) -> TodoItem | None:
    """The to-do this account's create named ``client_id`` made, if it was made."""
    result = await session.execute(
        select(TodoItem).where(TodoItem.user_id == user_id, TodoItem.client_id == client_id)
    )
    return result.scalar_one_or_none()


async def list_due_soon(
    session: AsyncSession,
    user_id: UUID,
    *,
    before_utc: datetime,
) -> list[TodoItem]:
    """Open todos with due_at at or before *before_utc*, soonest first.

    A date alone is held at the start of its day, so today's would come before a time
    that passed this morning; it is left out until its day has surely ended.
    """
    result = await session.execute(
        select(TodoItem)
        .where(
            TodoItem.user_id == user_id,
            TodoItem.checked.is_(False),
            TodoItem.due_at.isnot(None),
            TodoItem.due_at <= before_utc,
            or_(
                TodoItem.due_has_time.is_(True),
                TodoItem.due_at <= before_utc - timedelta(days=1),
            ),
        )
        .order_by(TodoItem.due_at.asc())
        .limit(5)
    )
    return list(result.scalars().all())


def _needed_first(user_id: UUID, limit: int) -> Any:
    """The ids of the ``limit`` to-dos a turn needs most: open before done, an open one
    by how far its due time is from now (undated last), then the most recently changed.

    By distance, not by due time: a fired one-off reminder stays open until it is ticked,
    and a hundred such stale ones, first by due time, pushed tomorrow's dentist and every
    undated to-do out of the prompt's read.
    """
    from_now = func.abs(func.extract("epoch", TodoItem.due_at - func.now()))
    open_distance = case((TodoItem.checked.is_(False), from_now))
    return (
        select(TodoItem.id)
        .where(TodoItem.user_id == user_id)
        .order_by(
            TodoItem.checked.asc(),
            open_distance.asc().nulls_last(),
            TodoItem.updated_at.desc(),
            TodoItem.id.asc(),
        )
        .limit(limit)
    )


async def list_for_user(
    session: AsyncSession,
    user_id: UUID,
    *,
    limit: int = 1000,
    offset: int = 0,
    populate_existing: bool = False,
    needed_first: bool = False,
) -> list[TodoItem]:
    """A page of the user's to-dos in list order (topic, then the user's order).

    ``needed_first``: the ``limit`` rows kept are the ones a turn needs most
    (``_needed_first``), not the first ``limit`` in list order, which cut an overdue
    reminder whose topic sorts late from the prompt and from a chat's edits.
    """
    statement = select(TodoItem).where(TodoItem.user_id == user_id)
    if needed_first:
        statement = statement.where(TodoItem.id.in_(_needed_first(user_id, limit)))
    result = await session.execute(
        statement.order_by(
            TodoItem.topic.asc(),
            TodoItem.sort_order.asc().nulls_last(),
            TodoItem.checked.asc(),
            TodoItem.created_at.desc(),
            TodoItem.id.asc(),
        )
        .limit(limit)
        .offset(offset)
        .execution_options(populate_existing=populate_existing)
    )
    return list(result.scalars().all())


async def list_after_id(
    session: AsyncSession,
    user_id: UUID,
    *,
    limit: int,
    cursor: UUID | None = None,
    completed_since: datetime | None = None,
) -> list[TodoItem]:
    """Traverse immutable IDs so edits cannot move rows across page boundaries.

    With ``completed_since``, completed rows last changed before it are left out.
    """
    statement = select(TodoItem).where(TodoItem.user_id == user_id)
    if completed_since is not None:
        statement = statement.where(
            or_(TodoItem.checked.is_(False), TodoItem.updated_at >= completed_since)
        )
    if cursor is not None:
        statement = statement.where(TodoItem.id > cursor)
    result = await session.execute(statement.order_by(TodoItem.id.asc()).limit(limit))
    return list(result.scalars().all())


async def has_completed_before(session: AsyncSession, user_id: UUID, before: datetime) -> bool:
    """The user has a completed row last changed before ``before``."""
    statement = select(
        exists().where(
            TodoItem.user_id == user_id,
            TodoItem.checked.is_(True),
            TodoItem.updated_at < before,
        )
    )
    return bool((await session.execute(statement)).scalar())


async def list_by_ids(session: AsyncSession, user_id: UUID, ids: list[UUID]) -> list[TodoItem]:
    """Reload a selected page after schedule writes without filling deleted slots."""
    result = await session.execute(
        select(TodoItem)
        .where(TodoItem.user_id == user_id, TodoItem.id.in_(ids))
        .order_by(TodoItem.id.asc())
        .execution_options(populate_existing=True)
    )
    return list(result.scalars().all())


async def next_sort_order(
    session: AsyncSession, user_id: UUID, topic: str, *, list_only: bool = True
) -> int:
    normalized = topic.strip() or DEFAULT_TOPIC
    stmt = select(func.max(TodoItem.sort_order)).where(
        TodoItem.user_id == user_id,
        TodoItem.topic == normalized,
    )
    if list_only:
        stmt = stmt.where(TodoItem.due_at.is_(None))
    result = await session.execute(stmt)
    current = result.scalar()
    return int(current or 0) + 1


async def get_by_id(session: AsyncSession, todo_id: UUID, user_id: UUID) -> TodoItem | None:
    result = await session.execute(
        select(TodoItem).where(TodoItem.id == todo_id, TodoItem.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def get_open_dated_duplicate(
    session: AsyncSession,
    user_id: UUID,
    *,
    content: str,
    due_at: datetime,
    due_has_time: bool = True,
) -> TodoItem | None:
    """Open reminder with the same case-insensitive title, due instant and kind: a date
    alone is not the same to-do as a time at its midnight (the unique, migration 0127)."""
    result = await session.execute(
        select(TodoItem).where(
            TodoItem.user_id == user_id,
            func.lower(TodoItem.content) == content.strip().lower(),
            TodoItem.due_at == due_at,
            TodoItem.due_has_time.is_(due_has_time),
            TodoItem.checked.is_(False),
        )
    )
    return result.scalar_one_or_none()


async def create(
    session: AsyncSession,
    *,
    user_id: UUID,
    content: str,
    topic: str = DEFAULT_TOPIC,
    chat_id: UUID | None = None,
    due_at: datetime | None = None,
    recurrence_rule: str | None = None,
    sort_order: int | None = None,
    due_has_time: bool = True,
    client_id: UUID | None = None,
    subtasks: list[dict[str, Any]] | None = None,
    commit: bool = True,
) -> TodoItem:
    normalized_topic = topic.strip() or DEFAULT_TOPIC
    resolved_sort = sort_order
    if resolved_sort is None and due_at is None:
        resolved_sort = await next_sort_order(session, user_id, normalized_topic)
    todo = TodoItem(
        user_id=user_id,
        content=content.strip(),
        topic=normalized_topic,
        chat_id=chat_id,
        due_at=due_at,
        due_has_time=due_has_time or due_at is None,
        recurrence_rule=recurrence_rule,
        sort_order=resolved_sort,
        client_id=client_id,
        subtasks=subtasks or [],
    )
    planned = write_log.planned()
    if planned is not None:
        return write_log.plan_create(planned, todo)
    # Every add goes through here (the list, a chat card's tap): one cap for all of them.
    try:
        await ensure_room_for_open(session, user_id)
    except TodoLimitError:
        # An add of a reminder already open adds nothing: the open-row unique answers it,
        # as it did before the cap (callers skip it or return the row that is there).
        if due_at is None or not await get_open_dated_duplicate(
            session, user_id, content=content, due_at=due_at, due_has_time=todo.due_has_time
        ):
            raise
    session.add(todo)
    if commit:
        await session.commit()
        await session.refresh(todo)
    else:
        await session.flush()
    return todo


async def update(
    session: AsyncSession, todo: TodoItem, *, commit: bool = True, **fields: Any
) -> TodoItem:
    if "due_at" in fields and fields["due_at"] != todo.due_at:
        fields["notification_sent_at"] = None
        fields["email_sent_at"] = None
        # Its reminder instant reads when the time was set; no other edit moves it.
        fields["due_set_at"] = datetime.now(UTC)
        # A new due_at is a time unless the write says otherwise: chat and live talk always
        # give one, and a cleared date leaves the undated row's flag true. A write that
        # moves a date alone (a repeat's next day) passes its flag.
        fields.setdefault("due_has_time", True)
    changes: dict[str, Any] = {}
    for key, value in fields.items():
        if hasattr(todo, key):
            if key == "topic" and isinstance(value, str):
                value = value.strip() or DEFAULT_TOPIC
            changes[key] = value
    planned = write_log.planned()
    if planned is not None:
        return cast(TodoItem, write_log.plan_update(planned, todo, changes))
    if changes.get("checked") is False and todo.checked:
        # Reopening a completed to-do adds an open one, as a new one does.
        await ensure_room_for_open(session, todo.user_id)
    for key, value in changes.items():
        setattr(todo, key, value)
    if commit:
        await session.commit()
        await session.refresh(todo)
    return todo


async def delete_by_id(
    session: AsyncSession, todo_id: UUID, user_id: UUID, *, commit: bool = True
) -> bool:
    planned = write_log.planned()
    if planned is not None:
        todo = await get_by_id(session, todo_id, user_id)
        return write_log.plan_delete(planned, todo_id, todo)
    result = cast(
        CursorResult[Any],
        await session.execute(
            delete(TodoItem).where(TodoItem.id == todo_id, TodoItem.user_id == user_id)
        ),
    )
    if commit:
        await session.commit()
    return result.rowcount > 0


async def delete_done_for_user(session: AsyncSession, user_id: UUID, *, commit: bool = True) -> int:
    """Every done to-do of the user, older ones the phone has not read included: how many went."""
    result = cast(
        CursorResult[Any],
        await session.execute(
            delete(TodoItem).where(TodoItem.user_id == user_id, TodoItem.checked.is_(True))
        ),
    )
    if commit:
        await session.commit()
    return int(result.rowcount or 0)


async def list_date_only(session: AsyncSession, user_id: UUID) -> list[TodoItem]:
    """The user's to-dos with a date and no time, done ones too."""
    result = await session.execute(
        select(TodoItem).where(
            TodoItem.user_id == user_id,
            TodoItem.due_at.isnot(None),
            TodoItem.due_has_time.is_(False),
        )
    )
    return list(result.scalars().all())


async def delete_all_for_user(session: AsyncSession, user_id: UUID) -> None:
    """Every to-do of the user; no commit."""
    await session.execute(delete(TodoItem).where(TodoItem.user_id == user_id))
