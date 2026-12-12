"""The saved to-dos read back in chat: one line per reminder, nothing invented.

Asked "what's on my to-do list?" (``read_asks``), a model listed a reminder whose card was
never tapped and left out one saved for that evening (2026-10-25). The reply to such a
question is the saved rows, written here; the model's list is never shown.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.todos import repository as todos_repo
from app.modules.todos.chat_language import TODO_LINK_FENCE
from app.modules.todos.due_day import has_time
from app.modules.todos.recurrence import RecurrenceRule, is_recurrence_rule
from app.services.time import time_context as time_context_service

# The rows a read-back may list from.
_READ_ROWS = 500
_HIDDEN_TOPICS = frozenset({"", "General", "Reminders"})
_READ_LIMIT = 30
_FAR = datetime(9999, 1, 1, tzinfo=UTC)
# The read-back of a list with nothing in it. It was "Nothing scheduled." alone, two words
# with no way on, right after the user asked to be reminded of something (live chat,
# 2026-12-07); ``read_back`` puts the To-do button under it (``EMPTY_REPLY``).
EMPTY_READING = "Your to-do list is empty."
EMPTY_REPLY = f"{EMPTY_READING}\n\n```{TODO_LINK_FENCE}\n```"


async def read_back(session: AsyncSession, user_id: UUID, user_timezone: str | None) -> str:
    """The user's saved to-dos, as the reply to a question about them; an empty list says so
    with the To-do button under it, the one place to add one."""
    items = await todos_repo.list_for_user(session, user_id, limit=_READ_ROWS, needed_first=True)
    reading = format_reminder_reading(items, user_timezone)
    return EMPTY_REPLY if reading == EMPTY_READING else reading


def format_reminder_reading(
    items: Sequence[Any], user_timezone: str | None, *, now: datetime | None = None
) -> str:
    """One line per saved reminder, one past its time marked overdue. Nothing in this text
    is invented."""
    now = now or datetime.now(UTC)
    open_lines: list[tuple[datetime, str]] = []
    done_names: list[str] = []
    for item in items:
        title = (getattr(item, "content", None) or "").strip()
        if not title:
            continue
        if getattr(item, "checked", False):
            done_names.append(title)
            continue
        due = getattr(item, "due_at", None)
        if isinstance(due, datetime):
            when = format_schedule_when(
                due, user_timezone, _kept_repeat(item), has_time=has_time(item)
            )
            stamp = due if due.tzinfo else due.replace(tzinfo=UTC)
        else:
            when = "no time"
            stamp = _FAR
        topic = (getattr(item, "topic", None) or "").strip()
        if isinstance(due, datetime) and _overdue(item, due, user_timezone, now):
            when = f"{when} (overdue)"
        line = f"{title} — {when}"
        if topic not in _HIDDEN_TOPICS:
            line = f"{line} · {topic}"
        open_lines.append((stamp, f"{line}."))
    open_lines.sort(key=lambda pair: pair[0])
    lines = [line for _stamp, line in open_lines[:_READ_LIMIT]]
    hidden = len(open_lines) - len(lines)
    if hidden > 0:
        lines.append(f"And {hidden} more.")
    if done_names:
        lines.append(_done_line(done_names))
    if not lines:
        return EMPTY_READING
    return "\n".join(lines)


def _done_line(names: list[str]) -> str:
    shown = names[:_READ_LIMIT]
    extra = len(names) - len(shown)
    done = "Done: " + ", ".join(shown) + "."
    return f"{done[:-1]}, and {extra} more." if extra else done


def format_schedule_when(
    due_at: datetime,
    user_timezone: str | None,
    repeat: RecurrenceRule | str | None = None,
    *,
    has_time: bool = True,
) -> str:
    """The day and clock of a reminder, "Thursday, Oct 15, 6:00 PM"; a date alone has
    no clock, "Thursday, Oct 15"."""
    tz = time_context_service.resolve_timezone(user_timezone)
    due_local = (
        due_at.astimezone(tz) if due_at.tzinfo else due_at.replace(tzinfo=UTC).astimezone(tz)
    )
    hour = due_local.strftime("%I").lstrip("0") or "0"
    when = f"{due_local.strftime('%A')}, {due_local.strftime('%b')} {due_local.day}"
    if has_time:
        when = f"{when}, {hour}:{due_local.strftime('%M')} {due_local.strftime('%p')}"
    if repeat:
        when = f"{when} · {repeat}"
    return when


def _overdue(item: Any, due: datetime, user_timezone: str | None, now: datetime) -> bool:
    """Past its time, and not one that repeats: "Study bio — Wednesday, Dec 9, 6:00 PM" was
    read back on Friday as if it were still to come (QA chat, 2026-12-11). A reminder with a
    date alone is overdue from the next day, where the user is."""
    if _kept_repeat(item) is not None:
        return False
    stamp = due if due.tzinfo else due.replace(tzinfo=UTC)
    if has_time(item):
        return stamp < now
    tz = time_context_service.resolve_timezone(user_timezone)
    return stamp.astimezone(tz).date() < now.astimezone(tz).date()


def _kept_repeat(item: Any) -> RecurrenceRule | None:
    rule = getattr(item, "recurrence_rule", None)
    return rule if is_recurrence_rule(rule) else None
