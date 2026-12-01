"""Live talk minutes per billing month and a trial, used through renewable leases
(owner, 2026-11-30; pre-launch review H12).

60 minutes per paid billing month, counted from the day the paid period started (every
month of a yearly plan too); a free trial gets 10 minutes for the whole trial. A call
holds one short lease the phone renews while it runs, so an end never reported costs at
most one lease, not the 15 minutes the mint used to reserve.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.speech import live_call
from app.services.quota import live_talk

_SETTINGS = Settings()
_NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


def _user(plan: str, started: datetime | None = None, *, trial: bool = False) -> Any:
    return SimpleNamespace(id=uuid4(), plan=plan, plan_period_started_at=started, plan_trial=trial)


@pytest.mark.parametrize(
    ("user", "cycle_id", "minutes", "resets_at"),
    [
        # No paid period from the store: the UTC calendar month, as before.
        (_user("pro"), "2026-12", 60, datetime(2027, 1, 1, tzinfo=UTC)),
        # Bought on 30 November: one allowance until 30 December, never two in two days.
        (
            _user("pro", datetime(2026, 11, 30, 9, 0, tzinfo=UTC)),
            f"p{int(datetime(2026, 11, 30, 9, 0, tzinfo=UTC).timestamp())}",
            60,
            datetime(2026, 12, 30, 9, 0, tzinfo=UTC),
        ),
        # A yearly plan bought in March: a new month's minutes every month of the year.
        (
            _user("pro", datetime(2026, 3, 21, 9, 0, tzinfo=UTC)),
            f"p{int(datetime(2026, 11, 21, 9, 0, tzinfo=UTC).timestamp())}",
            60,
            datetime(2026, 12, 21, 9, 0, tzinfo=UTC),
        ),
        # Started on the 31st: a shorter month's billing day is its last day.
        (
            _user("pro", datetime(2026, 1, 31, 9, 0, tzinfo=UTC)),
            f"p{int(datetime(2026, 11, 30, 9, 0, tzinfo=UTC).timestamp())}",
            60,
            datetime(2026, 12, 31, 9, 0, tzinfo=UTC),
        ),
        # A trial: 10 minutes for the whole trial, which no month renews.
        (
            _user("pro", datetime(2026, 12, 18, 8, 0, tzinfo=UTC), trial=True),
            f"t{int(datetime(2026, 12, 18, 8, 0, tzinfo=UTC).timestamp())}",
            10,
            None,
        ),
        # Free has no live talk, whatever a stale row says.
        (_user("free", datetime(2026, 12, 1, tzinfo=UTC), trial=True), "2026-12", 0, None),
    ],
)
def test_the_cycle_a_call_counts_against(user, cycle_id, minutes, resets_at) -> None:
    cycle = live_talk.live_talk_cycle(user, _SETTINGS, now=_NOW)
    assert cycle.id == cycle_id
    assert cycle.allowance_seconds == minutes * 60
    if minutes or resets_at:
        assert cycle.resets_at == resets_at


class _Clock:
    def __init__(self) -> None:
        self.ms = int(_NOW.timestamp() * 1000)

    def __call__(self) -> int:
        return self.ms

    def advance(self, seconds: int) -> None:
        self.ms += seconds * 1000


async def _mint(redis: Any, user_id: Any, *, lease: int = 150, allowance: int = 600) -> int:
    granted = await live_talk.reserve_live_talk_seconds(
        redis,
        user_id,
        allowance_seconds=allowance,
        max_session_seconds=lease,
        min_session_seconds=1,
        cycle="c1",
    )
    await live_talk.record_live_talk_reservation(
        redis, user_id, "call-1", reserved_seconds=granted, cycle="c1"
    )
    return granted


async def _renew(redis: Any, user_id: Any, *, allowance: int = 600, cap: int = 900) -> Any:
    return await live_talk.extend_live_talk_lease(
        redis,
        user_id,
        "call-1",
        lease_seconds=150,
        max_session_seconds=cap,
        allowance_seconds=allowance,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("allowance", "cap", "after_seconds", "left", "used"),
    [
        # 60 s into a 150 s lease: topped back up to 150 s from now (60 s more reserved).
        (600, 900, 60, 150, 210),
        # The month's minutes allow only 20 s more.
        (170, 900, 60, 110, 170),
        # The call's own cap (200 s in all) allows 50 s more.
        (600, 200, 60, 140, 200),
        # Renewed only after its lease ran out: the call is over (the server hung up).
        (600, 900, 151, 0, 150),
    ],
)
async def test_a_renewal_tops_the_lease_up_within_the_cap_and_the_allowance(
    fake_redis, monkeypatch, allowance, cap, after_seconds, left, used
) -> None:
    clock = _Clock()
    monkeypatch.setattr(live_talk, "now_ms", clock)
    user_id = uuid4()
    assert await _mint(fake_redis, user_id, allowance=allowance) == 150
    clock.advance(after_seconds)
    assert await _renew(fake_redis, user_id, allowance=allowance, cap=cap) == left
    assert await live_talk.live_talk_used_seconds(fake_redis, user_id, cycle="c1") == used


@pytest.mark.asyncio
async def test_an_unreported_end_costs_at_most_one_lease(fake_redis, monkeypatch) -> None:
    """The phone renewed twice, then went silent (killed, out of signal): the server's
    hang-up settles at the last lease's end, never the 15 minutes once reserved."""
    clock = _Clock()
    monkeypatch.setattr(live_talk, "now_ms", clock)
    user_id = uuid4()
    await _mint(fake_redis, user_id)
    for _ in range(2):
        clock.advance(60)
        await _renew(fake_redis, user_id)
    # Silence: the lease (150 s from the last renewal) runs out, then the hang-up settles.
    clock.advance(10_000)
    charged = await live_talk.settle_live_talk_session(fake_redis, user_id, "call-1")
    assert charged == 120 + 150
    assert await live_talk.live_talk_used_seconds(fake_redis, user_id, cycle="c1") == 270


@pytest.mark.asyncio
async def test_a_reported_end_charges_the_time_that_passed(fake_redis, monkeypatch) -> None:
    clock = _Clock()
    monkeypatch.setattr(live_talk, "now_ms", clock)
    user_id = uuid4()
    await _mint(fake_redis, user_id)
    clock.advance(60)
    await _renew(fake_redis, user_id)
    clock.advance(30)
    assert await live_talk.settle_live_talk_session(fake_redis, user_id, "call-1") == 90
    assert await live_talk.live_talk_used_seconds(fake_redis, user_id, cycle="c1") == 90


@pytest.mark.asyncio
async def test_a_renewal_of_no_running_call_is_none(fake_redis) -> None:
    assert await _renew(fake_redis, uuid4()) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("left", "finished"), [(90, False), (0, True), (None, True)])
async def test_a_lease_end_hangup_leaves_a_renewed_call_to_the_later_one(left, finished) -> None:
    finish = AsyncMock(return_value=True)
    with (
        patch.object(
            live_call.quota_service, "live_talk_seconds_left", AsyncMock(return_value=left)
        ),
        patch.object(live_call, "finish_session", finish),
        patch.object(live_call, "get_redis_client"),
    ):
        await live_call.handle_hangup_job(
            _SETTINGS, {"user_id": str(uuid4()), "session_id": "call-1", "lease_end": True}
        )
    assert finish.await_count == (1 if finished else 0)


@pytest.mark.asyncio
async def test_an_end_retry_hangs_up_whatever_the_lease() -> None:
    """``/live/end`` could not confirm the hang-up: its retry ends the call even with
    lease time left."""
    finish = AsyncMock(return_value=True)
    with (
        patch.object(live_call.quota_service, "live_talk_seconds_left", AsyncMock(return_value=90)),
        patch.object(live_call, "finish_session", finish),
        patch.object(live_call, "get_redis_client"),
    ):
        await live_call.handle_hangup_job(_SETTINGS, {"user_id": str(uuid4()), "session_id": "c"})
    finish.assert_awaited_once()


@pytest.mark.asyncio
async def test_renew_moves_the_hangup_to_the_new_lease_end(fake_redis, monkeypatch) -> None:
    clock = _Clock()
    monkeypatch.setattr(live_talk, "now_ms", clock)
    user = _user("pro")
    await _mint(fake_redis, user.id)
    await fake_redis.set(f"livetalk_call:{user.id}:call-1", "rtc_1")
    clock.advance(60)
    schedule = AsyncMock()
    with (
        patch.object(live_call.jobs, "schedule_job", schedule),
        patch.object(live_call.quota_service, "live_talk_cycle") as cycle,
    ):
        cycle.return_value = SimpleNamespace(allowance_seconds=600)
        left = await live_call.renew(fake_redis, _SETTINGS, user, "call-1")
    assert left == 150
    assert schedule.await_args is not None
    (_redis, job, payload), kwargs = schedule.await_args
    assert job == live_call.HANGUP_JOB
    assert payload == {"user_id": str(user.id), "session_id": "call-1", "lease_end": True}
    assert kwargs["delay_s"] == 150 + live_call._HANGUP_GRACE_SECONDS


@pytest.mark.asyncio
async def test_renew_of_an_ended_call_is_refused(fake_redis) -> None:
    with pytest.raises(live_call.SpeechRefusedError) as refused:
        await live_call.renew(fake_redis, _SETTINGS, _user("pro"), "gone")
    assert refused.value.code == "live_talk_session_ended"


@pytest.mark.asyncio
async def test_a_renewal_whose_hangup_cannot_be_queued_ends_the_call(
    fake_redis, monkeypatch
) -> None:
    # The lease was extended: with no job for its new end, a silent phone's call would run.
    clock = _Clock()
    monkeypatch.setattr(live_talk, "now_ms", clock)
    user = _user("pro")
    await _mint(fake_redis, user.id)
    await fake_redis.set(f"livetalk_call:{user.id}:call-1", "rtc_1")
    clock.advance(60)
    hang_up = AsyncMock(return_value="ended")
    with (
        patch.object(live_call.jobs, "schedule_job", AsyncMock(side_effect=ConnectionError)),
        patch.object(live_call.quota_service, "live_talk_cycle") as cycle,
        patch.object(live_call.openai_speech_gateway, "hangup_realtime_call", hang_up),
    ):
        cycle.return_value = SimpleNamespace(allowance_seconds=600)
        with pytest.raises(live_call.SpeechRefusedError) as refused:
            await live_call.renew(fake_redis, _SETTINGS, user, "call-1")
    assert refused.value.code == "live_talk_session_ended"
    hang_up.assert_awaited_once_with(_SETTINGS, "rtc_1")
