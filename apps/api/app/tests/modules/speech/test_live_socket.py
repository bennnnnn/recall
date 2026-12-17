"""Live talk's socket end to end, its providers faked: a spoken turn is transcribed, run as
the chat's own turn (which saves it), spoken back clip by clip in order, and charged its
audio; an interrupt stops the voice and the reply; a call the plan or the minutes do not
allow is refused (``speech.live_socket``, ``speech.live_turn``, ``chat.run_spoken_turn``)."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.modules.chat.transport.spoken_turn import SpokenTurn
from app.tests.api_support import api_user

_SOCKET = "app.modules.speech.live_socket"
_TURN = "app.modules.speech.live_turn"
# One second of Gemini's 24 kHz 16-bit mono PCM, as a WAV.
_ONE_SECOND_WAV = b"\0" * 44 + b"\0" * 48_000
_ROWS = {"user_message": {"id": "u"}, "assistant_message": {"id": "a"}}


def _settings() -> Settings:
    return Settings(monthly_live_talk_minutes=0, monthly_live_talk_minutes_pro=60)


@contextmanager
def _call(
    *,
    user: Any,
    reply: Any,
    words: str | None = "What is the capital of Australia?",
    synthesize: Any = None,
) -> Iterator[dict[str, Any]]:
    seen: dict[str, Any] = {}

    async def fake_synthesize(settings: Settings, text: str, **kw: Any) -> tuple[bytes, str]:
        seen.setdefault("spoken", []).append(text)
        return _ONE_SECOND_WAV, "audio/wav"

    with ExitStack() as stack:
        enter = stack.enter_context
        enter(patch(f"{_SOCKET}.get_settings", return_value=_settings()))
        enter(
            patch(f"{_SOCKET}.access_tokens.verify_access_token", AsyncMock(return_value=user.id))
        )
        enter(patch(f"{_SOCKET}.access_tokens.check_access", AsyncMock()))
        enter(patch(f"{_SOCKET}._load_user", AsyncMock(return_value=user)))
        enter(patch(f"{_SOCKET}.chat_history.get_chat", AsyncMock(return_value=MagicMock())))
        enter(patch(f"{_SOCKET}.saved_rows", AsyncMock(return_value=_ROWS)))
        enter(patch(f"{_TURN}.speech_service.transcribe_audio", AsyncMock(return_value=words)))
        enter(
            patch(
                f"{_TURN}.speech_service.synthesize_speech",
                synthesize or fake_synthesize,
            )
        )
        seen["turn"] = enter(patch(f"{_TURN}.run_spoken_turn", reply))
        yield seen


def _pro_user() -> Any:
    return api_user(plan="pro", ai_data_consent_at=datetime(2026, 1, 1, tzinfo=UTC))


def _turn_frame(turn_id: str = "t1") -> dict[str, Any]:
    audio = base64.b64encode(b"\x01" * 32_000).decode()
    return {
        "type": "turn",
        "turn_id": turn_id,
        "audio_base64": audio,
        "filename": "turn.m4a",
        "speech_ms": 2000,
        "ended_ms_ago": 700,
    }


def _until(ws: Any, kind: str) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    while True:
        frame = ws.receive_json()
        frames.append(frame)
        if frame["type"] in {kind, "error"}:
            return frames


def _open(client: TestClient, chat_id: str) -> Any:
    ws = client.websocket_connect(f"/ws/live-talk/{chat_id}")
    socket = ws.__enter__()
    socket.send_json({"type": "auth", "token": "tok", "language": "en"})
    return ws, socket


def test_live_talk_turn_is_transcribed_answered_spoken_in_order_and_charged() -> None:
    user = _pro_user()
    chat_id = str(uuid4())

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        for token in ["The capital ", "is Canberra.", " It was chosen", " in 1908."]:
            await kw["on_token"](token)
        return SpokenTurn(message_id="a", stopped=False, first_token_at=0.0)

    with _call(user=user, reply=AsyncMock(side_effect=reply)) as seen:
        client = TestClient(create_app())
        ws, socket = _open(client, chat_id)
        try:
            ready = socket.receive_json()
            assert ready == {"type": "ready", "remaining_seconds": 3600, "limit_seconds": 3600}
            socket.send_json(_turn_frame())
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)

    kinds = [frame["type"] for frame in frames]
    assert kinds == ["transcript", "audio", "audio", "turn_end"]
    assert frames[0]["text"] == "What is the capital of Australia?"
    audio = [frame for frame in frames if frame["type"] == "audio"]
    assert [(frame["seq"], frame["text"]) for frame in audio] == [
        (0, "The capital is Canberra."),
        (1, "It was chosen in 1908."),
    ]
    end = frames[-1]
    assert end["interrupted"] is False
    assert end["assistant_message"] == {"id": "a"}
    # Charged its audio: 2 s of speech and 2 s of reply.
    assert end["remaining_seconds"] == 3600 - 4
    # The words ran as the chat's own turn, in this chat (which saves it).
    kwargs = seen["turn"].await_args.kwargs
    assert kwargs["content"] == "What is the capital of Australia?"
    assert str(kwargs["chat_id"]) == chat_id


def test_live_talk_interrupt_stops_the_voice_and_the_reply() -> None:
    user = _pro_user()
    stopped: dict[str, bool] = {}

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        await kw["on_token"]("First sentence here. ")
        await kw["on_token"]("Second one")
        await asyncio.wait_for(kw["stop"].wait(), 5)
        stopped["stop"] = True
        return SpokenTurn(message_id="a", stopped=True, first_token_at=0.0)

    async def slow_synthesize(settings: Settings, text: str, **kw: Any) -> tuple[bytes, str]:
        await asyncio.sleep(30)
        return _ONE_SECOND_WAV, "audio/wav"

    with _call(user=user, reply=AsyncMock(side_effect=reply), synthesize=slow_synthesize):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json(_turn_frame())
            assert socket.receive_json()["type"] == "transcript"
            socket.send_json({"type": "interrupt"})
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)

    assert [frame["type"] for frame in frames] == ["turn_end"]
    assert frames[0]["interrupted"] is True
    assert stopped == {"stop": True}


def test_live_talk_clip_with_no_words_is_no_turn() -> None:
    with _call(user=_pro_user(), reply=AsyncMock(), words="  ") as seen:
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json(_turn_frame())
            frames = _until(socket, "no_speech")
        finally:
            ws.__exit__(None, None, None)
    assert frames == [{"type": "no_speech", "turn_id": "t1"}]
    seen["turn"].assert_not_awaited()


@pytest.mark.parametrize(
    "user, code",
    [
        (api_user(plan="free", ai_data_consent_at=datetime(2026, 1, 1, tzinfo=UTC)), "not_in_plan"),
        (api_user(plan="pro"), "consent_required"),
    ],
)
def test_live_talk_call_refused_says_why_and_ends(user: Any, code: str) -> None:
    with _call(user=user, reply=AsyncMock()):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            refusal = socket.receive_json()
        finally:
            ws.__exit__(None, None, None)
    assert refusal["type"] == "error"
    assert refusal["code"] == code
    assert refusal["ends_call"] is True


def test_live_talk_with_no_minutes_left_is_refused() -> None:
    user = _pro_user()
    with (
        _call(user=user, reply=AsyncMock()),
        patch(
            "app.modules.speech.live_socket.quota_service.live_talk_seconds_left",
            AsyncMock(return_value=0),
        ),
    ):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            refusal = socket.receive_json()
        finally:
            ws.__exit__(None, None, None)
    assert refusal["code"] == "live_talk_minutes_used"
    assert refusal["ends_call"] is True


def test_live_talk_bad_turn_frame_is_refused_without_a_turn() -> None:
    with _call(user=_pro_user(), reply=AsyncMock()) as seen:
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json({"type": "turn", "turn_id": "t1", "audio_base64": "not base64!"})
            refusal = socket.receive_json()
        finally:
            ws.__exit__(None, None, None)
    assert refusal["code"] == "invalid_frame"
    seen["turn"].assert_not_awaited()
