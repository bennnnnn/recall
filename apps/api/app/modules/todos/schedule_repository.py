"""Conditional writes for delayed recurring To-do catch-up and delivery results."""

from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import and_, case, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB, aggregate_order_by
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models.orm import TodoItem
from app.modules.todos.occurrences import TodoScheduleSnapshot


def _matches(snapshot: TodoScheduleSnapshot) -> ColumnElement[bool]:
    return and_(
        TodoItem.id == snapshot.id,
        TodoItem.user_id == snapshot.user_id,
        TodoItem.content == snapshot.content,
        TodoItem.due_at == snapshot.due_at,
        TodoItem.recurrence_rule == snapshot.recurrence_rule,
        TodoItem.checked == snapshot.checked,
        TodoItem.notification_sent_at == snapshot.notification_sent_at,
    )


def _unticked_lines() -> ColumnElement[Any]:
    """The row's own checklist, every line unticked, ids and order kept
    (``subtasks.unchecked`` in SQL). Read from the column the update writes, so a line
    added, renamed or ticked after the worker read the row is kept, only unticked."""
    line = (
        func.jsonb_array_elements(TodoItem.subtasks)
        .table_valued("value", with_ordinality="position")
        .render_derived(name="line")
    )
    restarted = func.jsonb_agg(
        aggregate_order_by(
            line.c.value.op("||")(literal({"checked": False}, JSONB)), line.c.position
        )
    )
    return select(func.coalesce(restarted, literal([], JSONB))).scalar_subquery()


async def advance_schedules_if_current(
    session: AsyncSession, advances: list[tuple[TodoScheduleSnapshot, datetime]]
) -> int:
    """Advance a fetched page in one statement without overwriting changed rows; how
    many moved."""
    if not advances:
        return 0
    values: dict[str, Any] = {
        "due_at": case({snapshot.id: due for snapshot, due in advances}, value=TodoItem.id),
        "due_set_at": func.now(),
        "notification_sent_at": None,
        "email_sent_at": None,
    }
    # The next occurrence starts its checklist over, as ticking it does
    # (``recurrence.completed_fields``). The checklist is no part of the match, and its lines
    # are the column's own, not the copy read: a line added, renamed or ticked while a push was
    # out still lets the occurrence move, and is kept, unticked.
    restarted = [
        snapshot.id
        for snapshot, _ in advances
        if any(line.get("checked") for line in snapshot.subtasks)
    ]
    if restarted:
        values["subtasks"] = case(
            (TodoItem.id.in_(restarted), _unticked_lines()), else_=TodoItem.subtasks
        )
    result = cast(
        CursorResult[Any],
        await session.execute(
            update(TodoItem)
            .where(or_(*(_matches(snapshot) for snapshot, _ in advances)))
            .values(**values)
            .execution_options(synchronize_session=False)
        ),
    )
    return result.rowcount


async def stamp_pushed_if_current(
    session: AsyncSession, snapshots: list[TodoScheduleSnapshot], *, sent_at: datetime
) -> int:
    """Stamp a page of pushed reminders sent in one statement; a row changed since it was
    read is left alone. A delivery is not a change to the to-do: ``updated_at`` stays.
    How many were stamped."""
    if not snapshots:
        return 0
    result = cast(
        CursorResult[Any],
        await session.execute(
            update(TodoItem)
            .where(or_(*(_matches(snapshot) for snapshot in snapshots)))
            .values(notification_sent_at=sent_at, updated_at=TodoItem.updated_at)
            .execution_options(synchronize_session=False)
        ),
    )
    return result.rowcount


async def move_due_day_if_current(
    session: AsyncSession, todo_id: UUID, *, was: datetime, to: datetime
) -> bool:
    """Hold one date alone on its day at ``to``; no commit. Whether it moved: one edited
    since it was read (another ``due_at``, or given a time) is left alone. Holding a date
    alone on its day is not an edit: ``updated_at``, which dates a completed row, stays."""
    result = cast(
        CursorResult[Any],
        await session.execute(
            update(TodoItem)
            .where(
                TodoItem.id == todo_id,
                TodoItem.due_at == was,
                TodoItem.due_has_time.is_(False),
            )
            .values(due_at=to, updated_at=TodoItem.updated_at)
            .execution_options(synchronize_session=False)
        ),
    )
    return result.rowcount > 0
