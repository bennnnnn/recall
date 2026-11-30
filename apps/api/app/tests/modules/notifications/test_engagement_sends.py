"""The engagement pushes' records in Redis, their messages, and the cycle that sends them."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.background import engagement_push_scheduler as scheduler
from app.core.config import Settings
from app.gateways.expo_push_gateway import HoldReason, PushHold, PushSendResult
from app.modules.notifications import engagement
from app.modules.notifications import push as push_service
from app.modules.notifications.engagement_rules import PushHistory
from app.modules.notifications.engagement_state import (
    UNSEEN_MAX_AGE_SECONDS,
    UNSEEN_REPLIES_KEY,
    follow_up_entry,
    forget_unseen_replies,
    latest_follow_up,
    note_unseen_reply,
    unseen_replies_due,
)
from app.tests.fakes import FakeSessionCM

NOW = datetime(2033, 6, 1, 16, 0, tzinfo=UTC)


async def test_unseen_replies_come_due_after_their_wait_and_go_after_a_day(fake_redis):
    fresh, due, stale = str(uuid4()), str(uuid4()), str(uuid4())
    await note_unseen_reply(fake_redis, fresh, now=NOW - timedelta(seconds=10))
    await note_unseen_reply(fake_redis, due, now=NOW - timedelta(minutes=5))
    await note_unseen_reply(
        fake_redis, stale, now=NOW - timedelta(seconds=UNSEEN_MAX_AGE_SECONDS + 1)
    )
    assert await unseen_replies_due(fake_redis, now=NOW, wait_seconds=60) == [due]
    await forget_unseen_replies(fake_redis, [due])
    later = NOW + timedelta(minutes=2)
    assert await unseen_replies_due(fake_redis, now=later, wait_seconds=60) == [fresh]


async def test_the_latest_follow_up_question_is_kept_whole(fake_redis):
    user, chat, reply = uuid4(), uuid4(), uuid4()
    assert await latest_follow_up(fake_redis, user) is None
    await _keep_follow_up(
        fake_redis, user_id=user, chat_id=chat, message_id=reply, question="  Why\nnot  trains? "
    )
    kept = await latest_follow_up(fake_redis, user)
    assert kept is not None
    assert (kept.chat_id, kept.message_id, kept.question) == (chat, reply, "Why not trains?")


def _push(user_id=None) -> engagement.EngagementPush:
    return engagement.EngagementPush(
        user_id=user_id or uuid4(),
        title="Pick up where you left off",
        body="Trip",
        data={"kind": "pick_up", "chat_id": str(uuid4())},
        history=PushHistory(engagement_pushed_at=NOW),
    )


def _token(user_id, platform="ios", channels=None):
    return SimpleNamespace(
        user_id=user_id,
        expo_push_token=f"ExponentPushToken[{uuid4()}]",
        platform=platform,
        android_channels=channels,
    )


def test_each_push_goes_to_each_device_quietly_and_briefly():
    push = _push()
    phone, tablet = _token(push.user_id), _token(push.user_id, "android", "updates")
    pairs = engagement.messages_for([push], [phone, tablet, _token(uuid4())])
    assert [message.message["to"] for message, _ in pairs] == [
        phone.expo_push_token,
        tablet.expo_push_token,
    ]
    first = pairs[0][0].message
    assert first["priority"] == "normal" and first["ttl"] == engagement.ENGAGEMENT_TTL_SECONDS
    assert first["data"] == push.data
    assert pairs[1][0].message["channelId"] == "recall-updates"


@pytest.mark.parametrize(
    "channels, data, expected",
    [
        ("updates", {"kind": "answer_ready"}, "recall-updates"),
        ("updates", {"type": "todo_reminder"}, "recall-reminders-v2"),
        ("tone", {"kind": "pick_up"}, "recall-reminders-v2"),  # an install without the channel
        ("split", {"kind": "pick_up"}, "recall-reminders"),
    ],
)
def test_android_puts_engagement_pushes_on_their_own_channel(channels, data, expected):
    assert push_service.android_channel_id(data, channels) == expected


@pytest.mark.parametrize(
    "delivered, holds, recorded",
    [
        ([True, False], [None, None], 1),
        ([False, False], [PushHold(HoldReason.AMBIGUOUS), None], 1),  # Expo may have it
        ([False, False], [PushHold(HoldReason.SERVER), PushHold(HoldReason.REJECTED)], 0),
    ],
)
async def test_a_delivered_push_is_recorded_and_a_failed_one_is_not(
    fake_redis, delivered, holds, recorded
):
    push = _push()
    tokens = [_token(push.user_id), _token(push.user_id)]
    result = PushSendResult(invalid_tokens=[], delivered=delivered, holds=holds)
    record = AsyncMock(return_value=recorded)
    session = AsyncMock()
    with (
        patch.object(scheduler, "SessionLocal", return_value=session),
        patch.object(scheduler.push_repo, "list_for_users", AsyncMock(return_value=tokens)),
        patch.object(scheduler.push_notifications, "dispatch_expo", AsyncMock(return_value=result)),
        patch.object(scheduler.engagement, "record_sent", record),
    ):
        session.__aenter__.return_value = session
        sent, stopped = await scheduler.send_engagement_pushes(
            Settings(), fake_redis, [push], AsyncMock(return_value=True)
        )
    assert (sent, stopped) == (recorded, False)
    if recorded:
        assert [p.user_id for p in record.await_args.args[1]] == [push.user_id]
    else:
        record.assert_not_awaited()


async def test_a_push_with_no_device_counts_as_tried(fake_redis):
    push = _push()
    attempted: set = set()
    dispatch = AsyncMock()
    with (
        patch.object(scheduler, "SessionLocal", FakeSessionCM()),
        patch.object(scheduler.push_repo, "list_for_users", AsyncMock(return_value=[])),
        patch.object(scheduler.push_notifications, "dispatch_expo", dispatch),
    ):
        assert await scheduler.send_engagement_pushes(
            Settings(), fake_redis, [push], AsyncMock(return_value=True), attempted
        ) == (0, False)
    dispatch.assert_not_awaited()
    assert attempted == {push.user_id}


async def test_a_throttled_send_stops_the_cycle(fake_redis):
    push = _push()
    result = PushSendResult(invalid_tokens=[], delivered=[False], throttled=True)
    session = AsyncMock()
    session.__aenter__.return_value = session
    with (
        patch.object(scheduler, "SessionLocal", return_value=session),
        patch.object(
            scheduler.push_repo, "list_for_users", AsyncMock(return_value=[_token(push.user_id)])
        ),
        patch.object(scheduler.push_notifications, "dispatch_expo", AsyncMock(return_value=result)),
    ):
        assert await scheduler.send_engagement_pushes(
            Settings(), fake_redis, [push], AsyncMock(return_value=True)
        ) == (0, True)


@pytest.mark.parametrize(
    "push_enabled, engagement_enabled, runs",
    [(True, True, True), (True, False, False), (False, True, False)],
)
async def test_the_kill_switch_stops_both_cycles(push_enabled, engagement_enabled, runs):
    settings = Settings(push_enabled=push_enabled, engagement_push_enabled=engagement_enabled)
    seen: list[bool] = []

    async def locked(**kwargs: object) -> None:
        seen.append(bool(kwargs["enabled"]))

    with patch.object(scheduler, "run_locked_cycle", side_effect=locked):
        await scheduler.run_answers_cycle(settings)
        await scheduler.run_nudges_cycle(settings)
    assert seen == [runs, runs]


async def _answers_cycle(fake_redis, batch, send) -> None:
    with (
        patch.object(scheduler, "get_redis_client", return_value=fake_redis),
        patch.object(scheduler, "SessionLocal", FakeSessionCM()),
        patch.object(scheduler.engagement, "answer_ready_pushes", AsyncMock(return_value=batch)),
        patch.object(scheduler, "send_engagement_pushes", send),
    ):
        lock = cast(Any, SimpleNamespace(refresh=AsyncMock()))
        await scheduler._answers_cycle(Settings(), lock)


async def test_the_answer_cycle_settles_what_it_tried_and_keeps_what_it_did_not(fake_redis):
    dropped, tried, untried, waiting = (str(uuid4()) for _ in range(4))
    for reply in (dropped, tried, untried, waiting):
        await note_unseen_reply(fake_redis, reply, now=NOW - timedelta(minutes=5))
    first, second = _push(), _push()
    batch = engagement.AnswerReadyBatch(
        pushes=[replace(first, entry=tried), replace(second, entry=untried)],
        settled=[dropped],
        deferred={waiting: (NOW + timedelta(hours=9)).timestamp()},
    )

    async def send(_settings, _redis, _pushes, _keep, attempted):
        # Expo throttled the cycle after the first push: the second was never tried.
        attempted.add(first.user_id)
        return 1, True

    await _answers_cycle(fake_redis, batch, AsyncMock(side_effect=send))
    assert await unseen_replies_due(fake_redis, now=NOW, wait_seconds=0) == [untried]
    later = NOW + timedelta(hours=10)
    assert sorted(await unseen_replies_due(fake_redis, now=later, wait_seconds=0)) == sorted(
        [untried, waiting]
    )


async def test_a_record_that_fails_after_a_send_still_settles_the_push(fake_redis):
    reply = str(uuid4())
    await note_unseen_reply(fake_redis, reply, now=NOW - timedelta(minutes=5))
    push = replace(_push(), entry=reply)

    async def send(_settings, _redis, _pushes, _keep, attempted):
        attempted.add(push.user_id)
        raise RuntimeError("database down")

    with pytest.raises(RuntimeError):
        await _answers_cycle(
            fake_redis, engagement.AnswerReadyBatch(pushes=[push]), AsyncMock(side_effect=send)
        )
    # Delivered once: not pushed again a minute later.
    assert await unseen_replies_due(fake_redis, now=NOW, wait_seconds=0) == []


async def _keep_follow_up(redis, *, user_id, chat_id, message_id, question) -> None:
    """What chat's related-prompts pipeline writes for a reply's first question."""
    entry = follow_up_entry(
        user_id=str(user_id), chat_id=str(chat_id), message_id=str(message_id), question=question
    )
    assert entry is not None
    await redis.set(*entry)


async def test_a_nudge_cycle_out_of_time_goes_on_where_it_stopped(fake_redis):
    first, second = uuid4(), uuid4()
    pages = {None: ([], first), first: ([], second), second: ([], None)}
    seen: list = []

    async def page(_session, _redis, *, now, after):
        seen.append(after)
        return pages[after]

    lock = cast(Any, SimpleNamespace(refresh=AsyncMock(return_value=True)))
    with (
        patch.object(scheduler, "get_redis_client", return_value=fake_redis),
        patch.object(scheduler, "SessionLocal", FakeSessionCM()),
        patch.object(scheduler.engagement, "nudge_page", AsyncMock(side_effect=page)),
        # Every cycle is out of time after its first page.
        patch.object(scheduler, "NUDGE_CYCLE_BUDGET_SECONDS", 0),
    ):
        await scheduler._nudges_cycle(Settings(), lock)  # out of time after one page
        assert await fake_redis.get(scheduler.NUDGES_CURSOR_KEY) == str(first)
        await scheduler._nudges_cycle(Settings(), lock)
        await scheduler._nudges_cycle(Settings(), lock)
    assert seen == [None, first, second]
    # Every page read was progress: the worker's heartbeat moved.
    assert lock.refresh.await_count == 3
    assert await fake_redis.get(scheduler.NUDGES_CURSOR_KEY) is None


async def test_noting_a_reply_trims_day_old_entries_with_the_cycle_off(fake_redis):
    stale = str(uuid4())
    await note_unseen_reply(
        fake_redis, stale, now=NOW - timedelta(seconds=UNSEEN_MAX_AGE_SECONDS + 60)
    )
    fresh = str(uuid4())
    await note_unseen_reply(fake_redis, fresh, now=NOW)
    assert await fake_redis.zrange(UNSEEN_REPLIES_KEY, 0, -1) == [fresh]
