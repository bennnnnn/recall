"""Live talk's socket end to end, its providers faked: a spoken turn is transcribed, run as
the chat's own turn (which saves it), spoken back clip by clip in order, and charged its
audio; an interrupt stops the voice and the reply; a call the plan or the minutes do not
allow is refused (``speech.live_socket``, ``speech.live_turn``, ``chat.run_spoken_turn``)."""

from __future__ import annotations

import asyncio
import base64
import time
from collections.abc import Iterator, Sequence
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core import spend_counter
from app.core.config import Settings
from app.exceptions import AuthenticationError
from app.main import create_app
from app.modules.chat.transport.spoken_turn import SpokenTurn
from app.modules.speech import service as speech_service
from app.modules.speech.live_early import EarlySpeech
from app.modules.speech.live_listen import Listener
from app.modules.speech.live_socket import _turn_ask
from app.modules.speech.live_talk import live_talk_available
from app.modules.speech.live_turn import TurnAsk
from app.modules.speech.service import ListenClip
from app.tests.api_support import api_user

_BACKUP_VOICE = "speech-tts-gemini-lite-model"
_SOCKET = "app.modules.speech.live_socket"
_TURN = "app.modules.speech.live_turn"
# One second of Gemini's 24 kHz 16-bit mono PCM, as a WAV.
_ONE_SECOND_WAV = b"\0" * 44 + b"\0" * 48_000
_ROWS = {"user_message": {"id": "u"}, "assistant_message": {"id": "a", "content": "Canberra."}}


def _settings() -> Settings:
    return Settings(monthly_live_talk_minutes=0, monthly_live_talk_minutes_pro=60)


@contextmanager
def _call(
    *,
    user: Any,
    reply: Any,
    words: str | None = "What is the capital of Australia?",
    synthesize: Any = None,
    lines: Sequence[Any] = (),
    rows: dict[str, Any] = _ROWS,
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
        enter(patch(f"{_SOCKET}.chat_history.recent_messages", AsyncMock(return_value=list(lines))))
        enter(patch(f"{_SOCKET}.saved_rows", AsyncMock(return_value=rows)))
        seen["transcribe"] = enter(
            patch(f"{_TURN}.speech_service.transcribe_audio", AsyncMock(return_value=words))
        )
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
        return SpokenTurn(message_id="a", first_token_at=0.0)

    with _call(user=user, reply=AsyncMock(side_effect=reply)) as seen:
        client = TestClient(create_app())
        ws, socket = _open(client, chat_id)
        try:
            ready = socket.receive_json()
            # No streamed transcriber by default: the phone records clips (owner, 2026-12-18).
            assert ready == {
                "type": "ready",
                "remaining_seconds": 3600,
                "limit_seconds": 3600,
                "live_listen": False,
            }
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
    assert end["assistant_message"] == _ROWS["assistant_message"]
    # Charged its audio: 2 s of speech and 2 s of reply.
    assert end["remaining_seconds"] == 3600 - 4
    # The words ran as the chat's own turn, in this chat (which saves it).
    kwargs = seen["turn"].await_args.kwargs
    assert kwargs["content"] == "What is the capital of Australia?"
    assert str(kwargs["chat_id"]) == chat_id


def test_live_talk_keeps_the_backup_voice_once_a_clip_s_engine_failed() -> None:
    """A clip Kokoro failed played on its backup: the rest of the reply asks the backup first,
    in one voice, as Listen does (review of #3111)."""
    readings: list[str | None] = []

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        for token in ["The capital is Canberra. ", "It was chosen in 1908. ", "It is inland."]:
            await kw["on_token"](token)
            await asyncio.sleep(0.05)
        return SpokenTurn(message_id="a", first_token_at=0.0)

    async def synthesize(settings: Settings, text: str, **kw: Any) -> tuple[bytes, str]:
        reading = kw["reading"]
        readings.append(reading.alias if reading else None)
        kw["on_played"](ListenClip(alias=_BACKUP_VOICE, language="en", usd=0.0))
        return _ONE_SECOND_WAV, "audio/wav"

    with _call(user=_pro_user(), reply=AsyncMock(side_effect=reply), synthesize=synthesize):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json(_turn_frame())
            _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)

    # The backup is asked for all that is left at once: its voice changes between requests.
    assert readings == [None, _BACKUP_VOICE]


def test_live_talk_interrupt_stops_the_voice_and_the_reply() -> None:
    user = _pro_user()
    stopped: dict[str, bool] = {}

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        await kw["on_token"]("First sentence here. ")
        await kw["on_token"]("Second one")
        await asyncio.wait_for(kw["stop"].wait(), 5)
        stopped["stop"] = True
        return SpokenTurn(message_id="a", first_token_at=0.0)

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


def test_live_talk_interrupt_charges_only_the_voice_that_can_have_played() -> None:
    """The server sends clips far ahead of the phone: a reply cut off just after its first clip
    went out charges the speech, not the ten seconds of voice already sent."""
    user = _pro_user()

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        for n in range(10):
            await kw["on_token"](f"Sentence number {n} of the story. ")
        await asyncio.wait_for(kw["stop"].wait(), 5)
        return SpokenTurn(message_id="a", first_token_at=0.0)

    with _call(user=user, reply=AsyncMock(side_effect=reply)):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json(_turn_frame())
            _until(socket, "audio")
            socket.send_json({"type": "interrupt"})
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)

    end = frames[-1]
    assert end["interrupted"] is True
    # 2 s of speech, and at most the moment between the first clip and the tap.
    assert end["remaining_seconds"] >= 3600 - 3


@pytest.mark.wall_clock
def test_live_talk_counts_an_interrupted_reply_from_when_the_phone_heard_it() -> None:
    """The phone's ``heard`` says when its first clip began playing: a reply cut before then
    charges only the speech, however long ago the first clip was sent."""
    user = _pro_user()

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        for n in range(10):
            await kw["on_token"](f"Sentence number {n} of the story. ")
        await asyncio.wait_for(kw["stop"].wait(), 5)
        return SpokenTurn(message_id="a", first_token_at=0.0)

    with _call(user=user, reply=AsyncMock(side_effect=reply)):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json(_turn_frame())
            _until(socket, "audio")
            time.sleep(1.5)  # sent 1.5 s ago: without ``heard`` that much voice is charged
            socket.send_json({"type": "heard", "turn_id": "t1", "first_audio_ms": 60_000})
            socket.send_json({"type": "interrupt"})
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)

    # The 2 s of speech, and the moment between ``heard`` and the cut (a second, rounded
    # up); counted from the first clip sent, 1.5 s more would be charged (3596).
    assert frames[-1]["remaining_seconds"] >= 3600 - 3


def test_live_talk_says_the_voice_was_cut_short_when_a_clip_cannot_be_made() -> None:
    """A clip no engine made stops the voice there, and ``turn_end`` says so, so the phone
    tells the user the rest is in the chat."""

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        for token in ["The capital is Canberra. ", "It was chosen in 1908. ", "It is inland."]:
            await kw["on_token"](token)
        return SpokenTurn(message_id="a", first_token_at=0.0)

    async def synthesize(settings: Settings, text: str, **kw: Any) -> tuple[bytes, str]:
        if "1908" in text:
            raise RuntimeError("every engine failed")
        return _ONE_SECOND_WAV, "audio/wav"

    with _call(user=_pro_user(), reply=AsyncMock(side_effect=reply), synthesize=synthesize):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json(_turn_frame())
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)

    assert frames[-1]["voice_cut_short"] is True
    # The first sentence only: nothing after the one that failed is said.
    assert len([frame for frame in frames if frame["type"] == "audio"]) == 1


def test_live_talk_cut_after_the_charge_gives_back_the_voice_never_played() -> None:
    """Text to speech outruns the phone: a reply is usually sent, and charged, whole while the
    phone is still playing its first clips. A tap after that gives back what never played."""
    user = _pro_user()

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        for n in range(10):
            await kw["on_token"](f"Sentence number {n} of the story. ")
        return SpokenTurn(message_id="a", first_token_at=0.0)

    with _call(user=user, reply=AsyncMock(side_effect=reply)):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json(_turn_frame())
            charged = _until(socket, "turn_end")[-1]
            socket.send_json({"type": "interrupt"})
            socket.send_json({"type": "end"})
            status = _until(socket, "status")[-1]
        finally:
            ws.__exit__(None, None, None)

    # Charged whole first: 2 s of speech and 10 s of voice.
    assert charged["remaining_seconds"] == 3600 - 12
    # The tap came a moment after the first clip went out: the rest comes back.
    assert status["remaining_seconds"] >= 3600 - 3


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


def _listening(**overrides: Any) -> ExitStack:
    """The call's transcriber opens (``live_listen``) and closes, faked."""
    stack = ExitStack()
    listener = Listener(session_id="live-x")
    stack.enter_context(patch(f"{_SOCKET}.listen_available", return_value=True))
    stack.enter_context(
        patch(
            f"{_SOCKET}.open_listener",
            overrides.get("open", AsyncMock(return_value=(listener, "v=0 answer"))),
        )
    )
    stack.enter_context(patch(f"{_SOCKET}.close_listener", overrides.get("close", AsyncMock())))
    return stack


def _text_frame(
    turn_id: str = "t1", text: str = "What is the capital of Australia?"
) -> dict[str, Any]:
    return {"type": "turn", "turn_id": turn_id, "text": text, "speech_ms": 2000, "ended_ms_ago": 80}


async def _one_clip_reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
    await kw["on_token"]("The capital is Canberra. ")
    return SpokenTurn(message_id="a", first_token_at=0.0, user_saved=True)


def test_live_talk_text_turn_needs_the_calls_own_transcriber() -> None:
    with _call(user=_pro_user(), reply=AsyncMock()) as seen:
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json(_text_frame())
            refusal = socket.receive_json()
        finally:
            ws.__exit__(None, None, None)
    assert refusal["code"] == "invalid_frame"
    seen["turn"].assert_not_awaited()


def test_live_talk_transcriber_opens_and_its_text_turn_skips_transcription() -> None:
    closed = AsyncMock()
    transcribe = AsyncMock(return_value="unused")
    with (
        _call(user=_pro_user(), reply=AsyncMock(side_effect=_one_clip_reply)) as seen,
        _listening(close=closed),
        patch(f"{_TURN}.speech_service.transcribe_audio", transcribe),
    ):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json({"type": "listen_offer", "sdp": "v=0 offer"})
            assert socket.receive_json() == {"type": "listen_answer", "sdp": "v=0 answer"}
            socket.send_json(_text_frame())
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    assert frames[0] == {
        "type": "transcript",
        "turn_id": "t1",
        "text": "What is the capital of Australia?",
    }
    transcribe.assert_not_awaited()
    assert seen["turn"].await_args.kwargs["content"] == "What is the capital of Australia?"
    # Its speech is held to the time since the call opened (about a second), not the 2 s sent.
    assert 3600 - 1 - 2 <= frames[-1]["remaining_seconds"] < 3600 - 1
    closed.assert_awaited_once()


def test_live_talk_transcriber_that_cannot_open_says_so() -> None:
    with (
        _call(user=_pro_user(), reply=AsyncMock()),
        _listening(open=AsyncMock(return_value=None)),
    ):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json({"type": "listen_offer", "sdp": "v=0 offer"})
            answer = socket.receive_json()
        finally:
            ws.__exit__(None, None, None)
    assert answer == {"type": "listen_failed"}


def test_live_talk_reply_stops_where_the_minutes_do() -> None:
    """3 s left: 2 s of speech leaves room for one 1 s clip; the second is not sent, the
    reply stops as a typed Stop, and the call is told no minutes are left."""

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        for token in ["One sentence here. ", "Another sentence. ", "A third one."]:
            await kw["on_token"](token)
        return SpokenTurn(message_id="a", first_token_at=0.0, user_saved=True)

    charge = AsyncMock(return_value=0)
    with (
        _call(user=_pro_user(), reply=AsyncMock(side_effect=reply)),
        patch(f"{_SOCKET}.quota_service.live_talk_seconds_left", AsyncMock(return_value=3)),
        patch(f"{_SOCKET}._charge", charge),
    ):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json(_turn_frame())
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    audio = [frame for frame in frames if frame["type"] == "audio"]
    assert len(audio) == 1
    assert frames[-1]["interrupted"] is True and frames[-1]["remaining_seconds"] == 0
    assert charge.call_args.args[2] == 3


def test_live_talk_failed_turn_still_charges_what_was_said() -> None:
    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        raise RuntimeError("model down")

    charge = AsyncMock(return_value=100)
    with (
        _call(user=_pro_user(), reply=AsyncMock(side_effect=reply)),
        patch(f"{_SOCKET}._charge", charge),
    ):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json(_turn_frame())
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    assert frames[-1]["type"] == "error"
    # 2 s of speech, no reply spoken.
    assert charge.call_args.args[2] == 2.0


def test_live_talk_clip_claiming_quiet_over_its_speech_is_charged_its_words() -> None:
    """A phone may say a clip held no speech after a long lead (review of #3198): the
    transcript is the server's own measure, so 250 characters heard are 10 s charged."""

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        raise RuntimeError("model down")

    charge = AsyncMock(return_value=100)
    with (
        _call(user=_pro_user(), reply=AsyncMock(side_effect=reply), words="a" * 250),
        patch(f"{_SOCKET}._charge", charge),
    ):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json({**_turn_frame(), "speech_ms": 0, "lead_ms": 40_000})
            _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    assert charge.call_args.args[2] == 10.0


def test_live_talk_barge_in_waits_for_the_stopped_turn() -> None:
    order: list[str] = []

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        if kw["content"] == "first":
            await asyncio.wait_for(kw["stop"].wait(), 5)
            await asyncio.sleep(0.2)
            order.append("first saved")
            return SpokenTurn(message_id="a", first_token_at=None, user_saved=True)
        order.append("second started")
        return SpokenTurn(message_id="b", first_token_at=None, user_saved=True)

    with _call(user=_pro_user(), reply=AsyncMock(side_effect=reply)), _listening():
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json({"type": "listen_offer", "sdp": "v=0 offer"})
            socket.receive_json()
            socket.send_json(_text_frame("t1", "first"))
            assert socket.receive_json()["type"] == "transcript"
            socket.send_json(_text_frame("t2", "second"))
            _until(socket, "turn_end")
            _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    assert order == ["first saved", "second started"]


@pytest.mark.parametrize(
    ("text", "speech_ms", "since", "charged"),
    [
        # The phone's length, when the words and the time allow it.
        ("Hello there", 2000, 30.0, 2.0),
        # Never under what the words take to say: 100 characters is 4 s.
        ("x" * 100, 0, 30.0, 4.0),
        # Never over the time since the turn before.
        ("Hello", 50_000, 3.0, 3.0),
    ],
)
def test_text_turn_speech_is_held_to_its_words_and_its_time(
    text: str, speech_ms: int, since: float, charged: float
) -> None:
    ask = TurnAsk(
        turn_id="t", audio=b"", filename="", speech_ms=speech_ms, ended_ms_ago=0, text=text
    )
    ask.max_speech_seconds = since
    assert ask.speech_seconds() == charged
    assert ask.path == "live"


@pytest.mark.parametrize(
    ("speech_ms", "lead_ms", "charged"),
    [
        # 20 s at 16 KB/s, 1 s of it speech after 19 s of quiet: the speech (was 10 s).
        (1000, 19_000, 1.0),
        # Without a lead, the size still holds a phone's length that says too little.
        (1000, 0, 10.0),
        # A lead longer than the clip leaves only the phone's length.
        (2500, 60_000, 2.5),
    ],
)
def test_clip_turn_charges_no_quiet_from_before_the_speech(
    speech_ms: int, lead_ms: int, charged: float
) -> None:
    ask = TurnAsk(
        turn_id="t",
        audio=b"x" * 320_000,
        filename="turn.m4a",
        speech_ms=speech_ms,
        ended_ms_ago=0,
        lead_ms=lead_ms,
    )
    assert ask.speech_seconds() == charged
    assert ask.path == "clip"


def test_clip_turn_with_a_claimed_lead_is_charged_what_its_words_take_to_say() -> None:
    # A phone claiming quiet over speech: 20 s of clip, no speech reported, 19 s of lead.
    ask = TurnAsk(
        turn_id="t",
        audio=b"x" * 320_000,
        filename="turn.m4a",
        speech_ms=0,
        ended_ms_ago=0,
        lead_ms=19_000,
    )
    assert ask.speech_seconds("a" * 200) == 8.0
    assert ask.speech_seconds() == 0.0


@pytest.mark.parametrize(
    ("lead", "kept"),
    [(18_540, 18_540), (40_900, 40_900), (41_130, 41_000), (10**9, 41_000), (-5, 0), ("19", 0)],
)
def test_turn_frame_holds_the_lead_to_a_plausible_one(lead: object, kept: int) -> None:
    frame = {
        "type": "turn",
        "turn_id": "t",
        "audio_base64": base64.b64encode(b"clip").decode(),
        "speech_ms": 900,
        "ended_ms_ago": 10,
        "lead_ms": lead,
    }
    ask = _turn_ask(frame)
    assert ask is not None
    assert ask.lead_ms == kept


def test_live_talk_interrupt_while_the_last_clips_are_made_still_ends_the_turn() -> None:
    """The model has finished and the last clips are being made when the user speaks over
    it: the turn still ends (interrupted, its rows sent), and the new one is answered."""

    async def reply(redis: Any, settings: Settings, **kw: Any) -> SpokenTurn:
        if kw["content"] == "first":
            await kw["on_token"]("A sentence the voice is still making. ")
        return SpokenTurn(message_id="a", first_token_at=0.0, user_saved=True)

    async def slow_synthesize(settings: Settings, text: str, **kw: Any) -> tuple[bytes, str]:
        await asyncio.sleep(30)
        return _ONE_SECOND_WAV, "audio/wav"

    with (
        _call(user=_pro_user(), reply=AsyncMock(side_effect=reply), synthesize=slow_synthesize),
        _listening(),
    ):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            socket.receive_json()
            socket.send_json({"type": "listen_offer", "sdp": "v=0 offer"})
            socket.receive_json()
            socket.send_json(_text_frame("t1", "first"))
            assert socket.receive_json()["type"] == "transcript"
            socket.send_json(_text_frame("t2", "second"))
            first = _until(socket, "turn_end")
            second = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    assert first[-1]["turn_id"] == "t1" and first[-1]["interrupted"] is True
    assert second[-1]["turn_id"] == "t2"


def test_live_talk_call_open_reads_the_users_own_spend_cap() -> None:
    """Everyone's spend is past Free's cap but under Pro's: a Pro call still opens."""
    seen: dict[str, Any] = {}

    async def gate(redis: Any, settings: Settings) -> None:
        spender = spend_counter.current_spender()
        seen["plan"] = spender.plan if spender else None

    with (
        _call(user=_pro_user(), reply=AsyncMock()),
        patch(f"{_SOCKET}.require_voice_spend_ok", gate),
    ):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            ready = socket.receive_json()
        finally:
            ws.__exit__(None, None, None)
    assert ready["type"] == "ready"
    assert seen["plan"] == "pro"


@pytest.mark.parametrize(
    "switch",
    ["speech_live_talk_enabled", "speech_transcription_enabled", "speech_tts_enabled"],
)
def test_live_talk_is_not_available_without_one_of_its_switches(switch: str) -> None:
    """With read-aloud off a call ran, and was charged, in silence (review of #3111): the
    status the phone reads and the socket both say not available."""
    off = _settings().model_copy(update={switch: False})
    assert live_talk_available(_settings()) is True
    assert live_talk_available(off) is False
    with (
        _call(user=_pro_user(), reply=AsyncMock()),
        patch(f"{_SOCKET}.get_settings", return_value=off),
    ):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            refused = socket.receive_json()
        finally:
            ws.__exit__(None, None, None)
    assert refused["type"] == "error" and refused["code"] == "not_available"


def test_a_call_with_no_turn_for_ten_minutes_ends() -> None:
    """A sign-out is remembered for one token lifetime, so a call silent past it took turns
    again, and its transcriber billed the silence (Claude on #3111): a quiet call ends."""
    with (
        _call(user=_pro_user(), reply=AsyncMock()),
        patch(f"{_SOCKET}._IDLE_SECONDS", 0.2),
    ):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            assert socket.receive_json()["type"] == "ready"
            ended = socket.receive_json()
            status = socket.receive_json()
        finally:
            ws.__exit__(None, None, None)
    assert ended["type"] == "error" and ended["code"] == "idle" and ended["ends_call"] is True
    assert status["type"] == "status"


def test_a_call_signed_out_on_another_device_ends_at_its_next_turn() -> None:
    """Each turn asks whether a sign-out revoked the call's token (expiry was checked at the
    open): a revoked token ends the call, unanswered (review of #3111)."""
    reply = AsyncMock()
    with (
        _call(user=_pro_user(), reply=reply),
        patch(
            f"{_SOCKET}.access_tokens.check_access",
            AsyncMock(side_effect=AuthenticationError("Token revoked")),
        ) as check,
    ):
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            assert socket.receive_json()["type"] == "ready"
            socket.send_json(_turn_frame())
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    assert frames[-1]["code"] == "unauthorized" and frames[-1]["ends_call"] is True
    assert check.call_args.kwargs == {"expired_ok": True}
    reply.assert_not_called()


@pytest.mark.parametrize(
    ("line", "reply_text", "heard"),
    [
        ("ሰላም እንዴት ነህ?", "Canberra.", ["am", "am"]),
        ("Hello there", "ሰላም! ምን ልርዳህ?", ["en", "am"]),
        ("Hello there", "Canberra.", ["en", "en"]),
    ],
)
def test_live_talk_in_an_english_app_listens_for_the_amharic_of_its_chat(
    line: str, reply_text: str, heard: list[str]
) -> None:
    """From the chat's last lines as the call opens, then from each saved reply."""
    rows = {**_ROWS, "assistant_message": {"id": "a", "content": reply_text}}
    with _call(
        user=_pro_user(),
        reply=AsyncMock(side_effect=_one_clip_reply),
        lines=[SimpleNamespace(role="user", content=line)],
        rows=rows,
    ) as seen:
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            _until(socket, "ready")
            for turn_id in ("t1", "t2"):
                socket.send_json(_turn_frame(turn_id))
                _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    calls = seen["transcribe"].call_args_list
    assert [call.kwargs["language"] for call in calls] == heard
    assert [call.kwargs["routes"] for call in calls] == [
        speech_service.live_talk_routes(language) for language in heard
    ]


def _early_frame(pcm: bytes, early_id: str = "e1", **over: Any) -> dict[str, Any]:
    audio = base64.b64encode(pcm).decode()
    return {"type": "early", "id": early_id, "sample_rate": 16_000, "audio_base64": audio, **over}


async def _shown_nowhere(early_id: str, text: str) -> None:
    pass


def _of_the_turn(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``frames`` without the words shown while the user still spoke."""
    return [frame for frame in frames if frame["type"] != "words"]


def _early_turn(turn_id: str = "t1", early_id: str = "e1") -> dict[str, Any]:
    frame = {"type": "turn", "turn_id": turn_id, "early": early_id, "speech_ms": 2000}
    return {**frame, "ended_ms_ago": 550, "lead_ms": 0}


def test_live_talk_words_of_a_pause_answer_the_turn_and_are_asked_once() -> None:
    with _call(user=_pro_user(), reply=AsyncMock(side_effect=_one_clip_reply)) as seen:
        seen["transcribe"].side_effect = ["What is the", "What is the capital of Australia?"]
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            _until(socket, "ready")
            socket.send_json(_early_frame(b"\1\0" * 16_000))
            socket.send_json(_early_frame(b"\2\0" * 16_000))
            socket.send_json(_early_turn())
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    assert _of_the_turn(frames)[0] == {
        "type": "transcript",
        "turn_id": "t1",
        "text": "What is the capital of Australia?",
    }
    # Once at each pause, the second time with all that was said, and none for the turn.
    clips = [call.args[1] for call in seen["transcribe"].call_args_list]
    assert [len(clip) - 44 for clip in clips] == [32_000, 64_000]
    assert clips[1][44:] == b"\1\0" * 16_000 + b"\2\0" * 16_000


def test_live_talk_shows_the_words_of_each_pause_while_the_user_speaks() -> None:
    with _call(user=_pro_user(), reply=AsyncMock()) as seen:
        seen["transcribe"].side_effect = ["What is the", "What is the capital?"]
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            _until(socket, "ready")
            shown = []
            for _ in range(2):
                socket.send_json(_early_frame(b"\1\0" * 16_000))
                shown.append(socket.receive_json())
        finally:
            ws.__exit__(None, None, None)
    assert shown == [
        {"type": "words", "id": "e1", "text": "What is the"},
        {"type": "words", "id": "e1", "text": "What is the capital?"},
    ]


async def test_words_written_late_are_not_shown_over_newer_ones_or_after_the_turn() -> None:
    writing: list[asyncio.Future[str]] = []
    shown: list[tuple[str, str]] = []

    async def transcribe(number: int, clip: bytes) -> tuple[str | None, float]:
        writing.append(asyncio.get_running_loop().create_future())
        return await writing[-1], 0.0

    async def show(early_id: str, text: str) -> None:
        shown.append((early_id, text))

    async def written(which: int, text: str) -> None:
        writing[which].set_result(text)
        await asyncio.sleep(0.01)

    early = EarlySpeech(transcribe, show)
    for _ in range(3):
        assert early.take(_early_frame(b"\1\0" * 100, "a"))
        await asyncio.sleep(0.01)
    await written(1, "How fast")
    await written(0, "How")
    assert shown == [("a", "How fast")]
    said = early.finish("a")
    await written(2, "How fast is it?")
    assert shown == [("a", "How fast")]
    assert said is not None and said.words is not None
    assert await said.words == ("How fast is it?", 0.0)


def test_live_talk_turn_asks_again_when_its_early_words_failed() -> None:
    with _call(user=_pro_user(), reply=AsyncMock(side_effect=_one_clip_reply)) as seen:
        seen["transcribe"].side_effect = [RuntimeError("down"), "What is the capital?"]
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            _until(socket, "ready")
            socket.send_json(_early_frame(b"\1\0" * 16_000))
            socket.send_json(_early_turn())
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    assert _of_the_turn(frames)[0]["text"] == "What is the capital?"


@pytest.mark.parametrize(
    "frame",
    [
        _early_frame(b""),
        _early_frame(b"\1"),
        _early_frame(b"\1\0", early_id=""),
        _early_frame(b"\1\0", sample_rate=1),
        _early_frame(b"\1\0", audio_base64="%"),
        _early_turn(early_id="never sent"),
    ],
)
def test_live_talk_refuses_a_bad_early_frame(frame: dict[str, Any]) -> None:
    with _call(user=_pro_user(), reply=AsyncMock()) as seen:
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            _until(socket, "ready")
            socket.send_json(frame)
            assert socket.receive_json()["code"] == "invalid_frame"
        finally:
            ws.__exit__(None, None, None)
    seen["transcribe"].assert_not_called()


def test_live_talk_keeps_a_part_of_long_speech_until_its_pause() -> None:
    with _call(user=_pro_user(), reply=AsyncMock(side_effect=_one_clip_reply)) as seen:
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            _until(socket, "ready")
            socket.send_json(_early_frame(b"\1\0" * 16_000, more=True))
            socket.send_json(_early_frame(b"\2\0" * 16_000))
            socket.send_json(_early_turn())
            _until(socket, "turn_end")
            # A turn that ends on a part is transcribed when it comes.
            socket.send_json(_early_frame(b"\3\0" * 16_000, "e2", more=True))
            socket.send_json(_early_turn("t2", "e2"))
            frames = _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    assert frames[0]["type"] == "transcript"
    clips = [call.args[1] for call in seen["transcribe"].call_args_list]
    assert [len(clip) - 44 for clip in clips] == [64_000, 32_000]


def test_live_talk_asks_for_no_early_words_an_account_may_not_have(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A limit reached with the call open: its pauses went on to be transcribed and paid for."""
    with _call(user=_pro_user(), reply=AsyncMock()) as seen:
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            _until(socket, "ready")
            monkeypatch.setattr(
                f"{_SOCKET}.quota_service.live_talk_seconds_left", AsyncMock(return_value=0)
            )
            socket.send_json(_early_frame(b"\1\0" * 16_000))
            socket.send_json(_early_turn())
            refusal = socket.receive_json()
        finally:
            ws.__exit__(None, None, None)
    assert (refusal["code"], refusal["ends_call"]) == ("live_talk_minutes_used", True)
    seen["transcribe"].assert_not_called()


@pytest.mark.parametrize(
    ("speech_ms", "lead_ms", "charged"),
    [(960, 40, 0.96), (0, 40, 0.91), (0, 900, 0.05), (9_000, 0, 1.25)],
)
def test_live_talk_charges_streamed_speech_without_its_pause(
    speech_ms: int, lead_ms: int, charged: float
) -> None:
    """Raw sound weighs 32 KB a second, the size rule's most: its pause was charged as speech."""
    ask = TurnAsk(
        turn_id="t1",
        audio=b"\0" * 40_044,
        filename="turn.wav",
        speech_ms=speech_ms,
        ended_ms_ago=0,
        lead_ms=lead_ms,
        clip_seconds=1.25,
    )
    assert ask.speech_seconds() == pytest.approx(charged)


def test_live_talk_counts_an_utterance_once_however_often_it_pauses() -> None:
    """Ten pauses a minute used the rate up, and the whole question was refused its early words."""
    pauses = 14
    with _call(user=_pro_user(), reply=AsyncMock(side_effect=_one_clip_reply)) as seen:
        client = TestClient(create_app())
        ws, socket = _open(client, str(uuid4()))
        try:
            _until(socket, "ready")
            for _ in range(pauses):
                socket.send_json(_early_frame(b"\1\0" * 1_600))
                time.sleep(0.01)
            socket.send_json(_early_turn())
            _until(socket, "turn_end")
        finally:
            ws.__exit__(None, None, None)
    # One for each pause, and none for the turn.
    assert seen["transcribe"].await_count == pauses


async def test_an_utterance_id_used_again_is_counted_again() -> None:
    """Two ids in turn got past the rate: the count was kept by the phone's own id."""
    numbers: list[int] = []

    async def transcribe(number: int, clip: bytes) -> tuple[str | None, float]:
        numbers.append(number)
        return "hi", 0.0

    early = EarlySpeech(transcribe, _shown_nowhere)
    for _ in range(3):
        assert early.take(_early_frame(b"\1\0" * 100, "a"))
        assert early.take(_early_frame(b"\1\0" * 100, "a"))
        assert early.take(_early_frame(b"\1\0" * 100, "b", more=True))
        await asyncio.sleep(0.01)
    await asyncio.sleep(0)
    assert len(numbers) == 6
    assert len(set(numbers)) == 3


async def test_early_words_under_way_are_few_and_the_turn_asks_for_the_whole() -> None:
    """Thirty pauses at once held thirty whole clips in memory."""
    asked: list[bytes] = []
    hold = asyncio.Event()

    async def transcribe(number: int, clip: bytes) -> tuple[str | None, float]:
        asked.append(clip)
        await hold.wait()
        return "words", 0.0

    early = EarlySpeech(transcribe, _shown_nowhere)
    for _ in range(10):
        assert early.take(_early_frame(b"\1\0" * 100, "a"))
    await asyncio.sleep(0)
    assert len(asked) == 3
    said = early.finish("a")
    assert said is not None and said.words is None
    hold.set()


async def test_words_are_written_while_the_user_speaks_only_when_they_are_shown() -> None:
    asked: list[int] = []
    shown: list[str] = []
    answers = [asyncio.get_running_loop().create_future() for _ in range(4)]

    async def transcribe(_number: int, clip: bytes) -> tuple[str | None, float]:
        asked.append(len(clip) - 44)
        text: str = await answers[len(asked) - 1]
        return text, 0.0

    async def show(_early_id: str, text: str) -> None:
        shown.append(text)

    async def said(number: int, text: str) -> None:
        answers[number].set_result(text)
        await asyncio.sleep(0.01)

    second = b"\1\0" * 1_000
    early = EarlySpeech(transcribe, show)
    assert early.take(_early_frame(second, "a", more=True))
    await asyncio.sleep(0.01)
    assert asked == []
    assert early.take(_early_frame(second, "a", more=True, show=True))
    # One ask at a time: this part's sound waits for the next.
    assert early.take(_early_frame(second, "a", more=True, show=True))
    await said(0, "Why is the.")
    assert (asked, shown) == ([4_000], ["Why is the"])
    assert early.take(_early_frame(second, "a", more=True, show=True))
    # A pause is asked about at once, beside a part's words, and its words are the turn's.
    assert early.take(_early_frame(second, "a"))
    await asyncio.sleep(0.01)
    assert asked == [4_000, 8_000, 10_000]
    await said(2, "Why is the water salty?")
    await said(1, "Why is the water")
    assert shown == ["Why is the", "Why is the water salty?"]
    turn = early.finish("a")
    assert turn is not None and turn.words is not None
    assert await turn.words == ("Why is the water salty?", 0.0)


async def test_a_long_run_of_speech_is_asked_about_less_often() -> None:
    asked: list[int] = []

    async def transcribe(_number: int, clip: bytes) -> tuple[str | None, float]:
        asked.append(len(clip))
        return "words", 0.0

    early = EarlySpeech(transcribe, _shown_nowhere)
    for _ in range(60):
        assert early.take(_early_frame(b"\1\0" * 11_200, "a", more=True, show=True))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
    assert 20 <= len(asked) <= 32
