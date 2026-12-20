"""When an engagement push may go out, and which nudge goes (``engagement_rules``)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.modules.notifications.engagement_rules import (
    Nudge,
    PushHistory,
    history_after_push,
    may_nudge,
    may_push,
    pick_nudge,
    push_hour_open,
    pushed_today,
)
from app.tests.fakes import make_user

# 15:00 in New York (UTC-5 in November).
NOW = datetime(2026, 11, 28, 20, 0, tzinfo=UTC)
CHAT_A, CHAT_B, CHAT_C = uuid4(), uuid4(), uuid4()


def _user(**columns: object):
    defaults: dict[str, object] = {
        "timezone": "America/New_York",
        "quiet_hours_enabled": True,
        "quiet_hours_start_minute": 22 * 60,
        "quiet_hours_end_minute": 7 * 60,
    }
    return make_user(**{**defaults, **columns})


@pytest.mark.parametrize(
    "utc_hour, quiet, expected",
    [
        (15, None, True),  # 10:00 local, the first hour
        (14, None, False),  # 09:00 local
        (0, None, True),  # 19:00 local, the last hour
        (1, None, False),  # 20:00 local
        (20, (14 * 60, 16 * 60), False),  # 15:00 inside quiet hours 14:00-16:00
        (20, (16 * 60, 18 * 60), True),
    ],
)
def test_push_hours_are_ten_to_eight_outside_quiet_hours(utc_hour, quiet, expected):
    user = _user()
    if quiet is not None:
        user.quiet_hours_start_minute, user.quiet_hours_end_minute = quiet
    at = datetime(2026, 11, 28, utc_hour, 0, tzinfo=UTC)
    if utc_hour < 5:
        at += timedelta(days=1)
    assert push_hour_open(user, at) is expected


@pytest.mark.parametrize(
    "last, expected",
    [
        (None, False),
        (NOW - timedelta(hours=4), True),  # 11:00 the same local day
        (datetime(2026, 11, 28, 4, 30, tzinfo=UTC), False),  # 23:30 the local day before
        (NOW - timedelta(days=1), False),
    ],
)
def test_one_push_a_day_on_the_users_calendar(last, expected):
    user = _user()
    assert pushed_today(user, PushHistory(engagement_pushed_at=last), NOW) is expected


@pytest.mark.parametrize(
    "unanswered, turned_after_last_push, expected",
    [
        (0, False, True),
        (2, False, True),
        (3, False, False),  # three in a row with no turn: stopped
        (5, False, False),
        (3, True, True),  # the user's next turn resumes them
    ],
)
def test_three_unanswered_pushes_stop_them_until_the_next_turn(
    unanswered, turned_after_last_push, expected
):
    last_push = NOW - timedelta(days=2)
    history = PushHistory(engagement_pushed_at=last_push, engagement_unanswered=unanswered)
    turn = (
        last_push + timedelta(hours=1) if turned_after_last_push else last_push - timedelta(days=1)
    )
    assert may_push(_user(), history, last_turn_at=turn, now=NOW) is expected


@pytest.mark.parametrize(
    "idle, before_last, expected",
    [
        (timedelta(days=2), None, True),
        (timedelta(days=1, hours=23), None, False),  # not quiet long enough for any nudge
        (timedelta(days=3), timedelta(days=6), False),  # two nudges this week already
        (timedelta(days=3), timedelta(days=7), True),
    ],
)
def test_a_nudge_needs_a_quiet_spell_and_keeps_to_two_a_week(idle, before_last, expected):
    history = PushHistory(
        engagement_pushed_at=NOW - timedelta(days=2),
        nudge_pushed_at=NOW - timedelta(days=2),
        nudge_prev_pushed_at=NOW - before_last if before_last else None,
    )
    turn = NOW - idle
    assert may_nudge(_user(), history, last_turn_at=turn, now=NOW) is expected


def test_a_nudge_obeys_the_hour_too():
    at_night = datetime(2026, 11, 29, 4, 0, tzinfo=UTC)  # 23:00 in New York
    assert not may_nudge(
        _user(), PushHistory(), last_turn_at=at_night - timedelta(days=5), now=at_night
    )


_OPTIONS = [
    Nudge("pick_up", CHAT_A, "Trip plan"),
    Nudge("follow_up", CHAT_A, "What about trains?"),
    Nudge("lesson", CHAT_B, "Python", 4),
]


@pytest.mark.parametrize(
    "idle_days, last_chat, last_kind, kind, chat",
    [
        (2, None, None, "pick_up", CHAT_A),  # only the last chat applies after two days
        (3, None, None, "lesson", CHAT_B),  # a lesson beats the rest
        (4, None, None, "lesson", CHAT_B),
        (4, CHAT_B, "lesson", "follow_up", CHAT_A),  # D after D never: the next one goes
        (3, CHAT_B, "lesson", "pick_up", CHAT_A),  # follow-up waits four days
        (5, CHAT_A, "pick_up", "lesson", CHAT_B),
        (2, CHAT_A, "pick_up", None, None),  # B after B in the same chat: none
        (2, CHAT_A, "follow_up", None, None),  # B after C in the same chat: none
    ],
)
def test_the_most_relevant_nudge_goes(idle_days, last_chat, last_kind, kind, chat):
    history = PushHistory(nudge_chat_id=last_chat, nudge_kind=last_kind)
    nudge = pick_nudge(_OPTIONS, idle=timedelta(days=idle_days), history=history)
    assert (nudge.kind if nudge else None, nudge.chat_id if nudge else None) == (kind, chat)


@pytest.mark.parametrize(
    "last_kind, expected",
    [
        ("pick_up", "follow_up"),  # C after B in its chat is another message (owner, 2026-11-30)
        ("follow_up", None),  # C after C, and B after C, in the same chat: neither
        (None, None),
    ],
)
def test_only_a_follow_up_may_follow_a_pick_up_in_its_chat(last_kind, expected):
    history = PushHistory(nudge_chat_id=CHAT_A, nudge_kind=last_kind)
    options = [Nudge("pick_up", CHAT_A, "Trip plan"), Nudge("follow_up", CHAT_A, "Trains?")]
    nudge = pick_nudge(options, idle=timedelta(days=4), history=history)
    assert (nudge.kind if nudge else None) == expected


@pytest.mark.parametrize(
    "turn_after_nudge, expected",
    [
        # The user came back to the nudged chat and chatted there: it may be nudged again.
        (True, "pick_up"),
        # The nudge is still unanswered: not the same chat again.
        (False, None),
    ],
)
def test_the_same_chat_rule_holds_only_while_the_last_nudge_is_unanswered(
    turn_after_nudge, expected
):
    pushed = NOW - timedelta(days=10)
    history = PushHistory(nudge_pushed_at=pushed, nudge_chat_id=CHAT_A, nudge_kind="pick_up")
    last_turn = pushed + timedelta(days=5) if turn_after_nudge else pushed - timedelta(days=1)
    options = [Nudge("pick_up", CHAT_A, "Trip plan")]
    nudge = pick_nudge(options, idle=NOW - last_turn, history=history, last_turn_at=last_turn)
    assert (nudge.kind if nudge else None) == expected


def test_a_push_after_a_turn_counts_one_and_a_nudge_moves_the_week():
    before = PushHistory(
        engagement_pushed_at=NOW - timedelta(days=5),
        engagement_unanswered=2,
        nudge_pushed_at=NOW - timedelta(days=5),
        nudge_prev_pushed_at=NOW - timedelta(days=9),
        nudge_chat_id=CHAT_A,
    )
    answered = history_after_push(
        before, kind="pick_up", chat_id=CHAT_C, last_turn_at=NOW - timedelta(days=3), now=NOW
    )
    assert answered == PushHistory(NOW, 1, NOW, NOW - timedelta(days=5), CHAT_C, "pick_up")
    unanswered = history_after_push(
        before, kind="lesson", chat_id=CHAT_B, last_turn_at=NOW - timedelta(days=6), now=NOW
    )
    assert unanswered.engagement_unanswered == 3


def test_an_answer_ready_push_leaves_the_nudges_week_alone():
    before = PushHistory(nudge_pushed_at=NOW - timedelta(days=1), nudge_chat_id=CHAT_A)
    after = history_after_push(
        before, kind="answer_ready", chat_id=CHAT_B, last_turn_at=NOW, now=NOW
    )
    assert after.engagement_pushed_at == NOW
    assert (after.nudge_pushed_at, after.nudge_chat_id) == (before.nudge_pushed_at, CHAT_A)


def test_answer_pushes_never_count_toward_the_unanswered_stop():
    """Three questions one evening, three answers pushed at the end of quiet hours: the
    nudges' stop after three unanswered is not reached by them."""
    history = PushHistory(engagement_unanswered=2, engagement_pushed_at=NOW - timedelta(days=3))
    asked = NOW - timedelta(hours=9)
    for minute in range(3):
        history = history_after_push(
            history,
            kind="answer_ready",
            chat_id=CHAT_B,
            last_turn_at=asked,
            now=NOW + timedelta(minutes=minute),
        )
        # The questions came after the last nudge: they answered it.
        assert history.engagement_unanswered == 0
    unanswered_nudges = PushHistory(engagement_unanswered=2, engagement_pushed_at=NOW)
    kept = history_after_push(
        unanswered_nudges, kind="answer_ready", chat_id=CHAT_B, last_turn_at=asked, now=NOW
    )
    assert kept.engagement_unanswered == 2
