"""The rows the engagement pushes read and write: who may get a nudge, and what was sent.

A user's last turn is their newest chat activity (``chats.updated_at``: a reply or a
picture turn), read per user over ``ix_chats_user_updated``; nothing is written on a turn.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import func

from app.models.orm import Chat, PushToken, User
from app.modules.notifications.engagement_rules import (
    NEW_NUDGE_HORIZON,
    NUDGE_WEEK,
    SHORTEST_NUDGE_IDLE,
    UNANSWERED_STOP,
    PushHistory,
)


async def nudge_candidates(
    session: AsyncSession, *, now: datetime, after: UUID | None, limit: int
) -> list[tuple[User, datetime]]:
    """Users a nudge might reach now, each with their last turn, by id after ``after``.

    The cheap rules are read here: push and engagement pushes on, a device, quiet long
    enough for the shortest nudge, under two nudges this week, not stopped by three
    unanswered pushes, and not done: a user never nudged since their last turn is read
    however long quiet; one already nudged since it only while a later nudge could still
    follow (``NEW_NUDGE_HORIZON``) and not after a follow-up question. So a user who left
    drops out of the scan until their next turn. The hour, the day and the nudge itself
    are the caller's.
    """
    last_turn = (
        select(func.max(Chat.updated_at))
        .where(Chat.user_id == User.id)
        .correlate(User)
        .scalar_subquery()
    )
    has_token = select(PushToken.id).where(PushToken.user_id == User.id).exists()
    stmt = (
        select(User, last_turn)
        .where(
            User.push_notifications_enabled.is_(True),
            User.push_engagement_enabled.is_(True),
            has_token,
            last_turn <= now - SHORTEST_NUDGE_IDLE,
            or_(
                User.nudge_prev_pushed_at.is_(None),
                User.nudge_prev_pushed_at <= now - NUDGE_WEEK,
            ),
            or_(
                User.engagement_unanswered < UNANSWERED_STOP,
                User.engagement_pushed_at.is_(None),
                last_turn > User.engagement_pushed_at,
            ),
            # A follow-up question since the last turn leaves nothing new to send until the
            # next one: no chat is nudged twice, and a lesson would have gone first.
            or_(
                User.nudge_kind.is_distinct_from("follow_up"),
                User.nudge_pushed_at.is_(None),
                last_turn > User.nudge_pushed_at,
            ),
            # Nudged since the last turn and past the last nudge that could follow it.
            or_(
                User.nudge_pushed_at.is_(None),
                last_turn > User.nudge_pushed_at,
                last_turn > now - NEW_NUDGE_HORIZON,
            ),
        )
        .order_by(User.id)
        .limit(limit)
    )
    if after is not None:
        stmt = stmt.where(User.id > after)
    rows = await session.execute(stmt)
    return [(user, turned) for user, turned in rows.all() if turned is not None]


async def record_push(session: AsyncSession, user_id: UUID, history: PushHistory) -> None:
    """Keep what a delivered engagement push changed on the user's row; no commit."""
    await session.execute(
        update(User)
        .where(User.id == user_id)
        .values(
            engagement_pushed_at=history.engagement_pushed_at,
            engagement_unanswered=history.engagement_unanswered,
            nudge_pushed_at=history.nudge_pushed_at,
            nudge_prev_pushed_at=history.nudge_prev_pushed_at,
            nudge_chat_id=history.nudge_chat_id,
            nudge_kind=history.nudge_kind,
            # Not the user's own change: updated_at stays.
            updated_at=User.updated_at,
        )
        .execution_options(synchronize_session=False)
    )
