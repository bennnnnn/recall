"""The course a learner is on, as the one memory line a lesson chat keeps.

``learning_progress`` writes "Learning Python lists: reached Lesson 3, ..." for a lesson
chat (the ``lesson_progress`` job); chat reads the line back in a prompt, and the
engagement push reads the newest one to offer the next lesson. The line's shape is here
once, for every reader.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Chat
from app.modules.memory.models import Memory
from app.modules.memory.ops import ACTIVE_STATUS

# The memory page a learning line is filed under.
LEARNING_TOPIC = "goals"
# The line ``lesson_progress`` writes, as the prompt's memory shows it.
PROGRESS_LINE = re.compile(
    r"\bLearning (?P<subject>[^\n:]{1,120}): reached Lesson (?P<lesson>\d{1,4})"
)


@dataclass(frozen=True, slots=True)
class Course:
    """What a lesson chat has reached: its subject, its last lesson and the chat."""

    subject: str
    lesson: int
    chat_id: UUID
    updated_at: datetime


def course_of(text: str) -> tuple[str, int] | None:
    """The subject and lesson number a learning line names, or None for any other fact."""
    found = PROGRESS_LINE.search(text or "")
    if found is None:
        return None
    return found.group("subject").strip(), int(found.group("lesson"))


async def latest_course(session: AsyncSession, user_id: UUID, *, since: datetime) -> Course | None:
    """The user's most recently advanced course, when its line changed since ``since``.

    Only an active line from a lesson chat counts: one the user muted or deleted, or one
    whose chat is gone or archived, offers no next lesson.
    """
    rows = await session.execute(
        select(Memory.text, Memory.source_chat_id, Memory.updated_at)
        .join(Chat, Chat.id == Memory.source_chat_id)
        .where(
            Chat.user_id == user_id,
            Chat.archived.is_(False),
            Memory.user_id == user_id,
            Memory.topic == LEARNING_TOPIC,
            Memory.status == ACTIVE_STATUS,
            Memory.source_chat_id.isnot(None),
            Memory.updated_at >= since,
            Memory.text.like("Learning %: reached Lesson %"),
        )
        .order_by(Memory.updated_at.desc())
        .limit(1)
    )
    row = rows.first()
    if row is None or row.source_chat_id is None:
        return None
    named = course_of(row.text)
    if named is None:
        return None
    subject, lesson = named
    return Course(subject, lesson, row.source_chat_id, row.updated_at)
