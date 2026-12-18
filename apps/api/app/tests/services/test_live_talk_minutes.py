"""Live talk minutes, counted from a call's audio, and what the phone reads of them.

A turn's audio (the user's speech and the reply spoken) is charged as the turn ends
(``quota.charge_live_talk_seconds``); the phone's status reads what is left of the cycle
(``speech.live_talk.live_talk_status``). Live talk's cost is no longer a counter of its own:
its transcription, reply and voice count toward the spend limits as a typed turn's do, so the
user's ceiling refuses a turn (``speech.live_socket``).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.speech.live_talk import live_talk_status
from app.services import quota as quota_service
from app.tests.api_support import api_user as _api_user


def api_user(**kw: Any) -> Any:
    """A signed-in account that agreed to the AI data notice."""
    return _api_user(ai_data_consent_at=datetime(2026, 1, 1, tzinfo=UTC), **kw)


@pytest.mark.asyncio
async def test_the_status_says_what_is_left_of_the_month(fake_redis) -> None:
    user = api_user(plan="pro")
    settings = Settings(monthly_live_talk_minutes_pro=60, live_talk_min_session_seconds=60)
    cycle = quota_service.live_talk_cycle(user, settings)
    await quota_service.charge_live_talk_seconds(fake_redis, user.id, cycle, 125.4)

    status = await live_talk_status(fake_redis, user, settings)

    assert status.enabled and status.entitled
    assert (status.remaining_seconds, status.limit_seconds) == (3600 - 126, 3600)
    assert (status.remaining, status.limit) == (57, 60)
    assert status.min_session_seconds == 60
    assert status.resets_at == cycle.resets_at


@pytest.mark.asyncio
async def test_a_plan_without_live_talk_is_not_entitled(fake_redis) -> None:
    status = await live_talk_status(fake_redis, api_user(plan="free"), Settings())
    assert status.enabled and not status.entitled
    assert status.remaining_seconds == status.limit_seconds == 0


@pytest.mark.asyncio
async def test_live_talk_switched_off_is_said(fake_redis) -> None:
    status = await live_talk_status(
        fake_redis, api_user(plan="pro"), Settings(speech_live_talk_enabled=False)
    )
    assert not status.enabled and not status.entitled


@pytest.mark.asyncio
async def test_the_users_ceiling_refuses_a_live_talk_turn(fake_redis) -> None:
    """A spoken turn is a chat turn: past the user's own ceiling its turn is refused, as a
    typed one is (it was outside every limit while live talk ran on OpenAI's realtime model)."""
    from app.core.readings import begin_turn
    from app.core.spend_counter import Spender, spending_for, user_spend_key
    from app.modules.speech import live_socket
    from app.modules.speech.gates import SpeechRefusedError

    user = api_user(plan="pro")
    await fake_redis.set(user_spend_key(str(user.id)), 6 * 1_000_000)
    settings = Settings(daily_global_spend_usd=1.0, daily_user_spend_usd_pro=5.0)
    with spending_for(Spender(str(user.id), "pro")):
        begin_turn()
        with pytest.raises(SpeechRefusedError) as refused:
            await live_socket._gate(fake_redis, settings, user)
    assert refused.value.code == "user_spend_cap"


@pytest.mark.asyncio
async def test_a_month_with_no_seconds_left_refuses_the_turn(fake_redis) -> None:
    from app.modules.speech import live_socket
    from app.modules.speech.gates import SpeechRefusedError

    user = api_user(plan="pro")
    settings = Settings(monthly_live_talk_minutes_pro=1)
    cycle = quota_service.live_talk_cycle(user, settings)
    assert await quota_service.charge_live_talk_seconds(fake_redis, user.id, cycle, 59) == 1
    assert await live_socket._gate(fake_redis, settings, user) == (user, 1)
    await quota_service.charge_live_talk_seconds(fake_redis, user.id, cycle, 1)
    with pytest.raises(SpeechRefusedError) as refused:
        await live_socket._gate(fake_redis, settings, user)
    assert refused.value.code == "live_talk_minutes_used"
