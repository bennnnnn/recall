from datetime import UTC, datetime, time, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import get_current_user
from app.core.etag import conditional_json
from app.models.orm import TodoItem, User
from app.modules.todos import crud as todos_crud
from app.modules.todos.due_day import has_time, local_day
from app.modules.todos.due_reminders import preview_instant, reminder_instant
from app.modules.todos.schemas import (
    ClearDoneOut,
    RecurrenceRule,
    ReminderPreviewOut,
    TodoCreate,
    TodoOut,
    TodoPageOut,
    TodoUpdate,
)

router = APIRouter(prefix="/todos", tags=["todos"])


# The phone reads every page of its window on a visit; 200 a page, like the drawer's
# chats, keeps one response bounded where 1000 rows a page was the whole list at once.
_MAX_TODOS_PAGE = 200


def _todo_out(item: TodoItem, user: User) -> TodoOut:
    """A row as the phone reads it, with the instant its reminder goes out and a date
    alone's day."""
    day = None if item.due_at is None or has_time(item) else local_day(item.due_at, user.timezone)
    return TodoOut.model_validate(item).model_copy(
        update={"notify_at": reminder_instant(item, user), "due_date": day}
    )


def _completed_since(days: int) -> datetime:
    """Midnight UTC ``days`` ago: the same all day, so an unchanged list keeps its ETag."""
    return datetime.combine(datetime.now(UTC).date() - timedelta(days=days), time(), UTC)


@router.get("/page", response_model=TodoPageOut)
async def list_todos_page(
    request: Request,
    limit: int = Query(default=_MAX_TODOS_PAGE, ge=1, le=_MAX_TODOS_PAGE),
    # The id of the last row read: a to-do's id orders its rows (no time ties to break).
    cursor: UUID | None = None,
    # Completed rows only from the last this many days; the rest on request
    # (code-health audit NET-16). Omitted: every row.
    completed_days: int | None = Query(default=None, ge=1, le=3650),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Response:
    since = _completed_since(completed_days) if completed_days is not None else None
    items, next_cursor = await todos_crud.list_todos_page(
        session, user, limit=limit, cursor=cursor, completed_since=since
    )
    older = (
        since is not None
        and cursor is None
        and await todos_crud.has_older_completed(session, user, since)
    )
    page = TodoPageOut(
        items=[_todo_out(item, user) for item in items],
        next_cursor=str(next_cursor) if next_cursor else None,
        older_completed=older,
    )
    return conditional_json(request, page)


@router.get("/reminder-preview", response_model=ReminderPreviewOut)
async def preview_reminder(
    due_at: datetime,
    recurrence_rule: RecurrenceRule | None = None,
    user: User = Depends(get_current_user),
) -> ReminderPreviewOut:
    """When a to-do due at ``due_at`` would remind if it were saved now: the to-do editor's
    "Remind at" for a due time it has not saved, the ``notify_at`` the save then returns."""
    return ReminderPreviewOut(
        notify_at=preview_instant(user, due_at, recurrence_rule, now=datetime.now(UTC))
    )


@router.post("", response_model=TodoOut, status_code=status.HTTP_201_CREATED)
async def create_todo(
    body: TodoCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> TodoOut:
    item = await todos_crud.create_todo(
        session,
        user,
        content=body.content,
        topic=body.topic,
        chat_id=body.chat_id,
        due_at=body.due_at,
        recurrence_rule=body.recurrence_rule,
        due_has_time=body.due_has_time,
        client_id=body.client_id,
        subtasks=body.subtasks,
    )
    return _todo_out(item, user)


@router.patch("/{todo_id}", response_model=TodoOut)
async def update_todo(
    todo_id: UUID,
    body: TodoUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> TodoOut:
    updated = await todos_crud.update_todo(
        session, user, todo_id, body.model_dump(exclude_unset=True)
    )
    return _todo_out(updated, user)


# Before "/{todo_id}": "done" is no to-do's id.
@router.delete("/done", response_model=ClearDoneOut)
async def clear_done_todos(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ClearDoneOut:
    return ClearDoneOut(deleted=await todos_crud.clear_done(session, user))


@router.delete("/{todo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_todo(
    todo_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> None:
    await todos_crud.delete_todo(session, user, todo_id)
