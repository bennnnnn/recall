"""When an engagement push may go out, and which nudge goes. Pure: no IO, no clock.

Four kinds. ``answer_ready``: a reply that finished after its phone left, and nobody has
read it since. Three nudges back after a quiet spell, in this order of preference: the
next lesson of a course in progress (``lesson``, no turn for 3 days), the last reply's
follow-up question (``follow_up``, 4 days), the last chat (``pick_up``, 2 days).

A nudge goes out only between 10:00 and 20:00 on the user's clock, never in their quiet
hours, and at most one a day; three in a row that no turn followed stop them until the
user's next turn. An answer-ready push is the answer to a question the user just asked
and left, as ChatGPT sends it (owner, 2026-12-19): at any hour but their quiet hours,
whatever else went out that day. A nudge also keeps to two a week and never opens the chat the last
nudge opened, but for the follow-up question after a "pick up where you left off": that is
another message (owner, 2026-11-30). The owner's design, 2026-11-28.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from app.models.orm import User
from app.services.time import time_context as time_context_service
from app.services.time.reminder_timing import in_quiet_hours

EngagementKind = Literal["answer_ready", "lesson", "follow_up", "pick_up"]
NudgeKind = Literal["lesson", "follow_up", "pick_up"]
ENGAGEMENT_KINDS: frozenset[str] = frozenset({"answer_ready", "lesson", "follow_up", "pick_up"})

# Preferred first when several nudges apply.
NUDGE_PRIORITY: tuple[NudgeKind, ...] = ("lesson", "follow_up", "pick_up")
# How long without a turn before each nudge applies.
NUDGE_IDLE: dict[NudgeKind, timedelta] = {
    "lesson": timedelta(days=3),
    "follow_up": timedelta(days=4),
    "pick_up": timedelta(days=2),
}
SHORTEST_NUDGE_IDLE = min(NUDGE_IDLE.values())
# Past the longest nudge's idle and a margin for push hours and the daily cap, no new nudge
# can follow one already sent since the last turn: such a user waits for their next turn.
NEW_NUDGE_HORIZON = max(NUDGE_IDLE.values()) + timedelta(days=3)
# The hours of the user's day a nudge may arrive in: from 10:00 until 20:00 (an answer-ready
# push keeps only to quiet hours, ``answer_hour_open``).
FIRST_PUSH_HOUR = 10
LAST_PUSH_HOUR = 20
# Two nudges in any seven days: the one before the last is a week old.
NUDGE_WEEK = timedelta(days=7)
# Nudges in a row with no turn after them, past which no nudge goes until the next turn
# (an answer-ready push neither counts toward it nor is held by it).
UNANSWERED_STOP = 3


@dataclass(frozen=True, slots=True)
class PushHistory:
    """The engagement pushes a user was sent, as their row keeps them."""

    engagement_pushed_at: datetime | None = None
    engagement_unanswered: int = 0
    nudge_pushed_at: datetime | None = None
    nudge_prev_pushed_at: datetime | None = None
    nudge_chat_id: UUID | None = None
    # The last nudge's kind (``NudgeKind``): a follow-up may follow a pick-up in its chat.
    nudge_kind: str | None = None

    @classmethod
    def of(cls, user: User) -> PushHistory:
        return cls(
            user.engagement_pushed_at,
            user.engagement_unanswered or 0,
            user.nudge_pushed_at,
            user.nudge_prev_pushed_at,
            user.nudge_chat_id,
            user.nudge_kind,
        )


@dataclass(frozen=True, slots=True)
class Nudge:
    """One nudge that applies: its kind, the chat it opens, and what its text names."""

    kind: NudgeKind
    chat_id: UUID
    # The chat's title, the follow-up question, or the course's subject.
    detail: str | None = None
    # The lesson it offers (``lesson`` only).
    lesson: int | None = None


def _local(user: User, at: datetime) -> datetime:
    return at.astimezone(time_context_service.resolve_timezone(user.timezone))


def answered_since_push(history: PushHistory, last_turn_at: datetime | None) -> bool:
    """A turn came after the last engagement push (or none was ever sent)."""
    if history.engagement_pushed_at is None:
        return True
    return last_turn_at is not None and last_turn_at > history.engagement_pushed_at


def push_hour_open(user: User, now: datetime) -> bool:
    """Between 10:00 and 20:00 on the user's clock, and outside their quiet hours."""
    hour = _local(user, now).hour
    return FIRST_PUSH_HOUR <= hour < LAST_PUSH_HOUR and not in_quiet_hours(user, now)


# How finely ``next_answer_hour`` steps through the user's day, and how far it looks.
_OPEN_STEP = timedelta(minutes=15)
_OPEN_HORIZON = timedelta(days=2)


def answer_hour_open(user: User, now: datetime) -> bool:
    """An answer-ready push may arrive: outside the user's quiet hours."""
    return not in_quiet_hours(user, now)


def next_answer_hour(user: User, now: datetime) -> datetime:
    """The first moment from ``now`` an answer-ready push may arrive (the end of the user's
    quiet hours), to the quarter hour; two days on when it never opens (then the reply has
    aged out)."""
    at = now
    while at - now < _OPEN_HORIZON:
        if answer_hour_open(user, at):
            return at
        at += _OPEN_STEP
    return now + _OPEN_HORIZON


def pushed_today(user: User, history: PushHistory, now: datetime) -> bool:
    """An engagement push already went out on the user's calendar day."""
    last = history.engagement_pushed_at
    return last is not None and _local(user, last).date() == _local(user, now).date()


def may_push(
    user: User, history: PushHistory, *, last_turn_at: datetime | None, now: datetime
) -> bool:
    """A nudge's own rules: its hours, one a day, and the stop after three unanswered. The
    answer-ready push has none of them, only quiet hours (``answer_hour_open``)."""
    if not push_hour_open(user, now) or pushed_today(user, history, now):
        return False
    return history.engagement_unanswered < UNANSWERED_STOP or answered_since_push(
        history, last_turn_at
    )


def may_nudge(
    user: User, history: PushHistory, *, last_turn_at: datetime | None, now: datetime
) -> bool:
    """A nudge back: quiet long enough for one, two a week, and ``may_push``."""
    if last_turn_at is None or now - last_turn_at < SHORTEST_NUDGE_IDLE:
        return False
    before_last = history.nudge_prev_pushed_at
    if before_last is not None and now - before_last < NUDGE_WEEK:
        return False
    return may_push(user, history, last_turn_at=last_turn_at, now=now)


# Nudge kinds that may open the chat the last nudge opened, after the kind named: the
# follow-up question says something new after "pick up where you left off".
_AGAIN_IN_THE_CHAT: frozenset[tuple[str, str]] = frozenset({("pick_up", "follow_up")})


def _repeats_the_last(option: Nudge, history: PushHistory, last_turn_at: datetime | None) -> bool:
    """The option opens the chat the last nudge opened, and says nothing new there, while
    that nudge is unanswered: a turn since it (the user came back) lifts the rule."""
    if option.chat_id != history.nudge_chat_id:
        return False
    pushed = history.nudge_pushed_at
    if pushed is not None and last_turn_at is not None and last_turn_at > pushed:
        return False
    return (history.nudge_kind or "", option.kind) not in _AGAIN_IN_THE_CHAT


def pick_nudge(
    options: Sequence[Nudge],
    *,
    idle: timedelta,
    history: PushHistory,
    last_turn_at: datetime | None = None,
) -> Nudge | None:
    """The one nudge to send: the first kind in ``NUDGE_PRIORITY`` that applies after
    ``idle`` without a turn, never one that repeats an unanswered last nudge's chat
    (``_repeats_the_last``)."""
    for kind in NUDGE_PRIORITY:
        if idle < NUDGE_IDLE[kind]:
            continue
        for option in options:
            if option.kind == kind and not _repeats_the_last(option, history, last_turn_at):
                return option
    return None


def history_after_push(
    history: PushHistory,
    *,
    kind: EngagementKind,
    chat_id: UUID,
    last_turn_at: datetime | None,
    now: datetime,
) -> PushHistory:
    """The row's history once a push of ``kind`` for ``chat_id`` went out at ``now``."""
    answered = answered_since_push(history, last_turn_at)
    if kind == "answer_ready":
        # An answer to the user's own question is no nudge left unanswered: it never counts
        # toward the stop (three answers pushed after one evening's questions would), though
        # the turn it answers still answers the nudges before it.
        return PushHistory(
            now,
            0 if answered else history.engagement_unanswered,
            history.nudge_pushed_at,
            history.nudge_prev_pushed_at,
            history.nudge_chat_id,
            history.nudge_kind,
        )
    unanswered = 1 if answered else history.engagement_unanswered + 1
    return PushHistory(now, unanswered, now, history.nudge_pushed_at, chat_id, kind)
