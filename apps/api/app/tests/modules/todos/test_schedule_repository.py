"""PostgreSQL coverage for conditional dated To-do persistence and ownership."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.models.orm import TodoItem
from app.modules.todos.occurrences import TodoScheduleSnapshot
from app.modules.todos.schedule_repository import (
    advance_schedules_if_current,
    stamp_pushed_if_current,
)
from app.repositories import users as users_repo


async def _new_todo(session):
    user = await users_repo.create(
        session,
        email=f"{uuid4()}@example.com",
        name="Test User",
        avatar_url=None,
        google_sub=str(uuid4()),
    )
    todo = TodoItem(
        user_id=user.id,
        content="Call Mom",
        topic="Reminders",
        checked=False,
        due_at=datetime(2026, 9, 5, 8, tzinfo=UTC),
        recurrence_rule="daily",
    )
    session.add(todo)
    await session.flush()
    return todo


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change", ["current", "due", "checked", "repeat", "content", "sent", "delete", "owner"]
)
async def test_delayed_delivery_only_updates_owned_unchanged_occurrence(db_session, change):
    todo = await _new_todo(db_session)
    snapshot = TodoScheduleSnapshot.from_todo(todo)
    if change == "due":
        todo.due_at += timedelta(days=4)
    elif change == "checked":
        todo.checked = True
    elif change == "repeat":
        todo.recurrence_rule = "weekdays"
    elif change == "content":
        todo.content = "Call Dad"
    elif change == "sent":
        todo.notification_sent_at = datetime(2026, 9, 5, 7, 50, tzinfo=UTC)
    elif change == "delete":
        await db_session.delete(todo)
    elif change == "owner":
        snapshot = replace(snapshot, user_id=uuid4())
    await db_session.flush()
    next_due = snapshot.due_at + timedelta(days=1)
    moved = await advance_schedules_if_current(db_session, [(snapshot, next_due)])
    assert moved == (1 if change == "current" else 0)
    if change == "delete":
        assert await db_session.get(TodoItem, snapshot.id) is None
        return
    await db_session.refresh(todo)
    if change == "current":
        assert todo.due_at == next_due
    elif change == "due":
        assert todo.due_at == snapshot.due_at + timedelta(days=4)
    else:
        assert todo.due_at == snapshot.due_at


@pytest.mark.asyncio
async def test_batch_catchup_advances_only_unchanged_snapshots(db_session):
    current = await _new_todo(db_session)
    edited = await _new_todo(db_session)
    deleted = await _new_todo(db_session)
    snapshots = [TodoScheduleSnapshot.from_todo(todo) for todo in [current, edited, deleted]]
    manual_due = edited.due_at + timedelta(days=4)
    edited.due_at = manual_due
    await db_session.delete(deleted)
    await db_session.flush()
    await advance_schedules_if_current(
        db_session,
        [(snapshot, snapshot.due_at + timedelta(days=1)) for snapshot in snapshots],
    )
    await db_session.refresh(current)
    await db_session.refresh(edited)
    assert current.due_at == snapshots[0].due_at + timedelta(days=1)
    assert edited.due_at == manual_due
    assert await db_session.get(TodoItem, snapshots[2].id) is None


@pytest.mark.asyncio
async def test_one_statement_stamps_a_page_and_skips_a_row_changed_since(db_session):
    """A chunk's pushes are stamped together; one edited after the read is left alone."""
    kept, edited = await _new_todo(db_session), await _new_todo(db_session)
    snapshots = [TodoScheduleSnapshot.from_todo(todo) for todo in (kept, edited)]
    edited.content = "Call Dad"
    await db_session.flush()
    sent_at = datetime(2026, 9, 5, 8, 1, tzinfo=UTC)

    assert await stamp_pushed_if_current(db_session, snapshots, sent_at=sent_at) == 1

    await db_session.refresh(kept)
    await db_session.refresh(edited)
    assert kept.notification_sent_at == sent_at
    assert edited.notification_sent_at is None


@pytest.mark.asyncio
async def test_a_rolled_over_occurrence_starts_its_checklist_over(db_session):
    """Moved on without being ticked, the next occurrence's lines are all unticked, ids and
    order kept; a to-do with nothing ticked keeps its checklist as it is."""
    ticked, plain = await _new_todo(db_session), await _new_todo(db_session)
    lines = [
        {"id": "a1", "content": "Stretch", "checked": True},
        {"id": "b2", "content": "Run", "checked": False},
        {"id": "c3", "content": "Shower", "checked": True},
    ]
    ticked.subtasks = lines
    plain.subtasks = [{"id": "d4", "content": "Read", "checked": False}]
    await db_session.flush()
    snapshots = [TodoScheduleSnapshot.from_todo(todo) for todo in [ticked, plain]]
    moved = await advance_schedules_if_current(
        db_session, [(snapshot, snapshot.due_at + timedelta(days=1)) for snapshot in snapshots]
    )
    assert moved == 2
    await db_session.refresh(ticked)
    await db_session.refresh(plain)
    assert ticked.subtasks == [{**line, "checked": False} for line in lines]
    assert plain.subtasks == [{"id": "d4", "content": "Read", "checked": False}]


@pytest.mark.asyncio
async def test_a_checklist_edited_while_a_push_is_out_is_kept_on_roll_over(db_session):
    """The phone saves the lines after the worker read the row: the occurrence still moves,
    and it moves the lines as they are now (the added one kept, the rename kept), unticked,
    never the copy the worker read."""
    todo = await _new_todo(db_session)
    todo.subtasks = [{"id": "a1", "content": "Warm up", "checked": True}]
    await db_session.flush()
    snapshot = TodoScheduleSnapshot.from_todo(todo)
    todo.subtasks = [
        {"id": "a1", "content": "Warm up well", "checked": True},
        {"id": "b2", "content": "Stretch", "checked": True},
    ]
    await db_session.flush()

    moved = await advance_schedules_if_current(
        db_session, [(snapshot, snapshot.due_at + timedelta(days=1))]
    )

    assert moved == 1
    await db_session.refresh(todo)
    assert todo.subtasks == [
        {"id": "a1", "content": "Warm up well", "checked": False},
        {"id": "b2", "content": "Stretch", "checked": False},
    ]


@pytest.mark.asyncio
async def test_a_line_ticked_after_the_read_is_unticked_on_roll_over(db_session):
    """Read with nothing ticked, a line ticked while the push was out: the next occurrence
    starts over all the same."""
    todo = await _new_todo(db_session)
    todo.subtasks = [{"id": "a1", "content": "Shoes", "checked": False}]
    await db_session.flush()
    snapshot = TodoScheduleSnapshot.from_todo(todo)
    todo.subtasks = [{"id": "a1", "content": "Shoes", "checked": True}]
    await db_session.flush()

    assert (
        await advance_schedules_if_current(
            db_session, [(snapshot, snapshot.due_at + timedelta(days=1))]
        )
        == 1
    )

    await db_session.refresh(todo)
    assert todo.subtasks == [{"id": "a1", "content": "Shoes", "checked": False}]
