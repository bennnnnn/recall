"""The one memory line a lesson chat keeps: "Learning Python: reached Lesson 3, ...".

Extraction reads only what the user says, so what was taught would never reach
memory. A new chat's "teach me python" reads this line to offer picking up
where the learner stopped. It is an ordinary fact: shown on the Memory page,
editable and deletable. A chat finds its line again by source chat and the
heading before the colon, and rewrites it in place after each lesson.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime
from types import MappingProxyType
from typing import Literal
from uuid import UUID

from app.core.config import Settings
from app.core.db import SessionLocal
from app.modules.memory import repository as memories_repo
from app.modules.memory.apply import apply_memory_facts
from app.modules.memory.courses import LEARNING_TOPIC
from app.modules.memory.locks import (
    acquire_memory_write_lock,
    keep_memory_write_lock,
    release_memory_write_lock,
    stop_keeping,
)
from app.modules.memory.ops import is_active_memory, normalize_memory_text
from app.modules.memory.switch import memory_switch_on
from app.modules.memory.topics import fact_topic, topic_memory_type
from app.modules.memory.writes_repository import MemoryFactWrite
from app.repositories import users as users_repo

logger = logging.getLogger(__name__)


_COVERED = " Covered: "


def _heading(text: str) -> str:
    return normalize_memory_text(text).split(":", 1)[0].casefold()


def _learned_line(
    text: str, topics: Mapping[str, datetime | None], since: datetime | None, saved: str = ""
) -> str | None:
    """The line without the topics taught while memory was off (before it came back on at
    ``since``), but for those the saved line covers. None when no lesson was taught since: the
    one it says was reached is one of them."""
    if since is None or not topics:
        return normalize_memory_text(text)
    since_then = {topic for topic, at in topics.items() if at is None or at > since}
    if not since_then:
        return None
    covered = set(saved.partition(_COVERED)[2].split("; "))
    kept = [topic for topic in topics if topic in since_then or topic in covered]
    head, label, _all = text.partition(_COVERED)
    return normalize_memory_text(f"{head}{label}{'; '.join(kept)}")


async def record_learning_progress(
    settings: Settings,
    *,
    user_id: UUID,
    chat_id: UUID,
    text: str,
    started_at: datetime | None,
    topics: Mapping[str, datetime | None] = MappingProxyType({}),
) -> Literal["skipped_lock"] | None:
    """Add or rewrite this chat's learning line. Best-effort; never raises.

    ``topics``: what the line covers, with when each was last taught.

    A hand edit to memory after the lessons began (the user may have deleted
    this line) stops a new line being added, as the history scan does. Lessons
    taught while memory was off are not in the line.
    """
    clean = normalize_memory_text(text)
    if not clean:
        return None
    try:
        lock_token = await acquire_memory_write_lock(user_id)
        if not lock_token:
            return "skipped_lock"
        keeper = keep_memory_write_lock(user_id, lock_token)
        try:
            async with SessionLocal() as session:
                user = await users_repo.get_by_id(session, user_id)
                if user is None or not memory_switch_on(user):
                    return None
                facts = await memories_repo.list_for_user(
                    session, user_id, include_muted=True, include_superseded=False
                )
            current = next(
                (
                    fact
                    for fact in facts
                    if fact.source_chat_id == chat_id and _heading(fact.text) == _heading(clean)
                ),
                None,
            )
            if current is not None:
                line = _learned_line(text, topics, user.memory_on_since, current.text)
                # Muted by the user, nothing new, or already says this.
                if not is_active_memory(current) or line is None:
                    return None
                if normalize_memory_text(current.text) == line:
                    return None
                write = MemoryFactWrite(
                    op="update",
                    type=current.type,
                    text=line,
                    confidence=1.0,
                    match_text=current.text,
                    topic=fact_topic(current),
                    source_chat_id=chat_id,
                )
                expected = {current.id: current.text}
            else:
                edited_at = user.memory_edited_at
                line = _learned_line(text, topics, user.memory_on_since)
                if line is None or (edited_at and started_at and edited_at > started_at):
                    return None
                write = MemoryFactWrite(
                    op="add",
                    type=topic_memory_type(LEARNING_TOPIC),
                    text=line,
                    confidence=1.0,
                    topic=LEARNING_TOPIC,
                    source_chat_id=chat_id,
                )
                expected = {}
            await apply_memory_facts(
                settings,
                user_id=user_id,
                writes=[write],
                session_factory=SessionLocal,
                expected_facts=expected,
            )
        finally:
            stop_keeping(keeper)
            await release_memory_write_lock(user_id, lock_token)
    except Exception:
        logger.exception("learning progress write failed user_id=%s", user_id)
    return None
