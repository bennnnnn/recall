"""Live talk's transcriber (``speech.live_listen``): the server mints and opens one OpenAI
transcription session for the call, keeps it as a dictation call so ``end`` and the
``dictation_hangup`` job hang it up, takes no voice input from the day, and logs and counts
its cost per call. And a turn's saved rows never borrow another turn's line
(``live_turn.saved_rows``)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.gateways.openai_speech_gateway import RealtimeCallResult, RealtimeClientSecretResult
from app.modules.speech import live_listen, live_turn

_GATEWAY = "app.modules.speech.live_listen.openai_speech_gateway"


def _settings(**kw: Any) -> Settings:
    return Settings(openai_api_key="sk-test", **kw)


def test_live_listen_needs_its_switch_and_openais_key() -> None:
    assert live_listen.listen_available(_settings()) is True
    assert (
        live_listen.listen_available(_settings(live_talk_live_transcription_enabled=False)) is False
    )
    assert live_listen.listen_available(Settings(openai_api_key="")) is False


@pytest.mark.asyncio
async def test_live_listen_opens_a_call_the_hangup_job_holds(fake_redis: Any) -> None:
    user_id = uuid4()
    schedule = AsyncMock()
    with (
        patch(
            f"{_GATEWAY}.create_transcription_client_secret",
            AsyncMock(return_value=RealtimeClientSecretResult(value="ek_1", expires_at=0)),
        ),
        patch(
            f"{_GATEWAY}.create_realtime_call",
            AsyncMock(return_value=RealtimeCallResult(answer_sdp="v=0 a", call_id="rtc_1")),
        ),
        patch("app.modules.speech.dictation.jobs.schedule_job", schedule),
    ):
        opened = await live_listen.open_listener(
            fake_redis, _settings(), user_id, offer_sdp="v=0 o", language="en", seconds_left=600
        )
    assert opened is not None
    listener, answer = opened
    assert answer == "v=0 a"
    assert await fake_redis.get(f"dictation_call:{user_id}:{listener.session_id}") in {
        b"rtc_1",
        "rtc_1",
    }
    # Hung up by the job at the call's limit, whatever the phone does.
    assert schedule.await_args.kwargs["delay_s"] == 600 + 30
    # No voice input of the day was taken.
    assert not await fake_redis.keys("dictation_slot:*")


@pytest.mark.asyncio
async def test_live_listen_that_cannot_schedule_its_hangup_hangs_up_now(fake_redis: Any) -> None:
    hangup = AsyncMock(return_value="ended")
    with (
        patch(
            f"{_GATEWAY}.create_transcription_client_secret",
            AsyncMock(return_value=RealtimeClientSecretResult(value="ek_1", expires_at=0)),
        ),
        patch(
            f"{_GATEWAY}.create_realtime_call",
            AsyncMock(return_value=RealtimeCallResult(answer_sdp="v=0 a", call_id="rtc_1")),
        ),
        patch("app.modules.speech.dictation.jobs.schedule_job", AsyncMock(side_effect=OSError)),
        patch(f"{_GATEWAY}.hangup_realtime_call", hangup),
    ):
        opened = await live_listen.open_listener(
            fake_redis, _settings(), uuid4(), offer_sdp="v=0 o", language="en", seconds_left=60
        )
    assert opened is None
    hangup.assert_awaited_once()


@pytest.mark.asyncio
async def test_live_listen_close_hangs_up_and_counts_its_cost(
    fake_redis: Any, caplog: pytest.LogCaptureFixture
) -> None:
    listener = live_listen.Listener(session_id="live-x", opened_at=0.0)
    end = AsyncMock()
    spend = AsyncMock()
    with (
        patch("app.modules.speech.live_listen.dictation.end", end),
        patch("app.modules.speech.live_listen.quota_service.record_voice_spend", spend),
        patch("app.modules.speech.live_listen.time.monotonic", return_value=120.0),
        caplog.at_level("INFO"),
    ):
        await live_listen.close_listener(fake_redis, _settings(), uuid4(), listener)
    assert end.await_args.kwargs == {"heard": True}
    assert spend.await_args.args[1] == pytest.approx(2 * live_listen.USD_PER_MINUTE)
    assert "live_talk_listen seconds=120.0" in caplog.text


def _session(last_user: Any) -> Any:
    @asynccontextmanager
    async def session() -> Any:
        yield SimpleNamespace()

    return session


@pytest.mark.parametrize(
    ("user_saved", "content", "kept"),
    [
        (True, "Is it raining?", True),
        # Another turn's line (a barge-in's, a typed one) is never this turn's.
        (True, "something else", False),
        # This turn never saved its line.
        (False, "Is it raining?", False),
    ],
)
@pytest.mark.asyncio
async def test_saved_rows_with_no_reply_keep_only_this_turns_line(
    user_saved: bool, content: str, kept: bool
) -> None:
    row = SimpleNamespace(content=content)
    with (
        patch.object(live_turn, "SessionLocal", _session(row)),
        patch.object(live_turn.chat_history, "last_user_message", AsyncMock(return_value=row)),
        patch.object(
            live_turn.MessageOut,
            "model_validate",
            side_effect=lambda r: SimpleNamespace(model_dump=lambda mode: {"content": r.content}),
        ),
    ):
        rows = await live_turn.saved_rows(
            uuid4(), None, words="Is it raining?", user_saved=user_saved
        )
    assert rows["assistant_message"] is None
    assert (rows["user_message"] is not None) is kept
