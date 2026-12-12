"""Facts about what the user is doing now fade once they stop saying them (owner, 2026-12-11).

A fact on the recent-work, schedule, goals or side-projects page that the user has not said
again (``last_confirmed_at``) for its page's span is marked superseded, with no successor: no
reply reads it, the Memory page no longer lists it, and it no longer counts toward the
active-fact cap. Said again, it is saved afresh, since a superseded fact is no exact match
(``ops.exact_fact``). Who the user is (profile, preferences, interests, tech stack, notes)
never fades, and nor does a fact they asked to keep ("remember …", ``EXPLICIT_IMPORTANCE``).
A muted fact is the server's own verdict and stays as it is, and nothing fades while memory
is off.

"Unsaid" is the user's messages': the extraction model writes nothing for a fact it already
holds, so each message the chat-history index embeds moves the clock of the fading facts it
says again (``confirm_said_again``, after ``message_index``). A forget reaches a faded fact
(``repository.list_for_user(include_faded=True)``, a delete in ``writes_repository``), and a
fact said afresh deletes with its faded copies (``link_faded``).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models.orm import MessageChunk, User
from app.modules.memory.models import Memory
from app.modules.memory.ops import ACTIVE_STATUS, EXPLICIT_IMPORTANCE, SUPERSEDED_STATUS

# How close a message's vector comes to a fact for the message to say it again: "still
# grinding on my invoicing app lol" is 0.56 from "User is building an invoicing app", "my
# knees hurt after the run" 0.31 from "User wants to run a 10k", and an unrelated message
# never past 0.17 (12 pairs, 2026-12-11).
SAID_AGAIN_SIMILARITY = 0.30

# Days since the user last said it, by page.
FADE_AFTER_DAYS: dict[str, int] = {
    "recent-work": 60,
    "schedule": 120,
    "goals": 180,
    "side-projects": 180,
}


async def fade_stale_facts(session: AsyncSession, now: datetime, *, limit: int) -> list[UUID]:
    """Fade up to ``limit`` stale facts; the users whose memory changed, for their caches.
    The caller commits, then drops those caches."""
    stale = or_(
        *(
            and_(Memory.topic == topic, Memory.last_confirmed_at < now - timedelta(days=days))
            for topic, days in FADE_AFTER_DAYS.items()
        )
    )
    kept = or_(Memory.importance.is_(None), Memory.importance < EXPLICIT_IMPORTANCE)
    # Memory off: nothing can say a fact again, so nothing fades (review of #3012).
    memory_on = select(User.id).where(User.id == Memory.user_id, User.memory_enabled.is_(True))
    conditions = (Memory.status == ACTIVE_STATUS, stale, kept, memory_on.exists())
    ids = select(Memory.id).where(*conditions).limit(limit).scalar_subquery()
    result = await session.execute(
        update(Memory)
        # Said again, kept or muted while the fade waited on the row: Postgres re-reads only
        # this outer condition, so it repeats them.
        .where(Memory.id.in_(ids), *conditions)
        .values(status=SUPERSEDED_STATUS, superseded_at=now)
        .returning(Memory.user_id)
        .execution_options(synchronize_session=False)
    )
    return list(result.scalars())


async def link_faded(session: AsyncSession, fact: Memory) -> None:
    """A fact said afresh is what its faded copies became: each points to it, so deleting it
    deletes them too (``erase.delete_fact_rows`` follows ``superseded_by_id``). Unlinked, a
    faded row outlived the user's delete in the export and the recall index (review of
    #3012)."""
    await session.execute(
        update(Memory)
        .where(
            Memory.user_id == fact.user_id,
            Memory.status == SUPERSEDED_STATUS,
            Memory.superseded_by_id.is_(None),
            Memory.id != fact.id,
            func.lower(Memory.text) == fact.text.lower(),
        )
        .values(superseded_by_id=fact.id)
        .execution_options(synchronize_session=False)
    )


async def confirm_said_again(
    session: AsyncSession, user_id: UUID, message_id: UUID, now: datetime
) -> int:
    """Move the clock of each fading fact the user's message says again, by the vectors the
    chat-history index already holds: the extraction model writes nothing for a fact it
    already has, so a fact talked about every week would otherwise fade (review of #3012).
    The caller commits. Returns how many facts it kept current."""
    said = (
        select(MessageChunk.id)
        .where(
            MessageChunk.message_id == message_id,
            MessageChunk.user_id == user_id,
            MessageChunk.role == "user",
            MessageChunk.embedding.is_not(None),
            MessageChunk.embedding.cosine_distance(Memory.embedding) <= 1 - SAID_AGAIN_SIMILARITY,
        )
        .exists()
    )
    result = await session.execute(
        update(Memory)
        .where(
            Memory.user_id == user_id,
            Memory.status == ACTIVE_STATUS,
            Memory.topic.in_(FADE_AFTER_DAYS),
            Memory.embedding.is_not(None),
            said,
        )
        # Said again is no edit: the page keeps its "Updated" date (``updated_at`` would take
        # ``now()`` on any update; review of #3012).
        .values(last_confirmed_at=now, updated_at=Memory.updated_at)
        .execution_options(synchronize_session=False)
    )
    return int(getattr(result, "rowcount", 0) or 0)


def faded_row() -> ColumnElement[bool]:
    """A fact that faded: superseded with nothing that replaced it."""
    return and_(Memory.status == SUPERSEDED_STATUS, Memory.superseded_by_id.is_(None))
