"""Facts about what the user is doing now fade once they stop saying them (owner, 2026-12-11).

A fact on the recent-work, schedule, goals or side-projects page that the user has not said
again (``last_confirmed_at``) for its page's span is marked superseded, with no successor: no
reply reads it, the Memory page no longer lists it, and it no longer counts toward the
active-fact cap. Said again, it is saved afresh, since a superseded fact is no exact match
(``ops.exact_fact``). Who the user is (profile, preferences, interests, tech stack, notes)
never fades, and nor does a fact they asked to keep ("remember …", ``EXPLICIT_IMPORTANCE``).
A muted fact is the server's own verdict and stays as it is.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.memory.models import Memory
from app.modules.memory.ops import ACTIVE_STATUS, EXPLICIT_IMPORTANCE, SUPERSEDED_STATUS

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
    ids = (
        select(Memory.id)
        .where(Memory.status == ACTIVE_STATUS, stale, kept)
        .limit(limit)
        .scalar_subquery()
    )
    result = await session.execute(
        update(Memory)
        .where(Memory.id.in_(ids))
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
