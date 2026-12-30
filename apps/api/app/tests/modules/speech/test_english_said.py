"""English said in an Amharic live talk call is written in English (2026-12-29)."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.gateways import transcription_gateway
from app.modules.speech import live_turn
from app.modules.speech import service as speech_service

_SETTINGS = Settings(mock_llm_enabled=False, openrouter_api_key="k")


def _heard(
    monkeypatch: pytest.MonkeyPatch, *, told: str, gemini: str | None, whisper: str | None
) -> None:
    async def ask(_settings: Settings, _audio: bytes, **kwargs: Any) -> str | None:
        if kwargs.get("language") == "am":
            return told
        # Whisper answers only for a clip it calls English.
        return whisper if kwargs["heard_in"] == frozenset({"en"}) else gemini

    monkeypatch.setattr(transcription_gateway, "transcribe_via_openrouter", ask)


def _call(monkeypatch: pytest.MonkeyPatch) -> live_turn.LiveCall:
    monkeypatch.setattr(live_turn.quota_service, "record_voice_spend", AsyncMock())
    return live_turn.LiveCall(
        redis=MagicMock(),
        settings=_SETTINGS,
        user_id=uuid4(),
        chat_id=uuid4(),
        client_timezone=None,
        language="en",
        model=None,
        send=AsyncMock(),
        amharic=True,
    )


def _ask() -> live_turn.TurnAsk:
    return live_turn.TurnAsk(
        turn_id="t", audio=b"\1" * 40_000, filename="turn.m4a", speech_ms=900, ended_ms_ago=0
    )


@pytest.mark.parametrize(
    ("told", "gemini", "whisper", "words"),
    [
        ("ኖት ማች", "Not much.", "not much", "Not much."),
        ("I said not much.", "I said not much.", None, "I said not much."),
        ("ደህና ነኝ", "देना नहीं", "There's no name.", "ደህና ነኝ"),
        ("ስምህ ማን ነው?", "Simic, Manno", "Simuch man now.", "ስምህ ማን ነው?"),
        ("በጣም ጥሩ", "Batam tiru", None, "በጣም ጥሩ"),
        # One word both hear alike is still Amharic's "yes".
        ("አዎ", "Oh.", "Oh.", "አዎ"),
        ("ሰላም ነው", None, None, "ሰላም ነው"),
    ],
)
async def test_a_clip_two_transcribers_write_alike_in_english_is_english(
    monkeypatch: pytest.MonkeyPatch,
    told: str,
    gemini: str | None,
    whisper: str | None,
    words: str,
) -> None:
    _heard(monkeypatch, told=told, gemini=gemini, whisper=whisper)
    text, spent = await live_turn.transcribe(_call(monkeypatch), _ask())
    assert text == words
    assert spent >= speech_service.clip_spend(speech_service.GEMINI_ROUTE, 40_000)


async def test_amharic_words_wait_only_so_long_for_the_english_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hang(*_args: Any, **_kwargs: Any) -> str | None:
        await asyncio.Event().wait()
        return "never"

    _heard(monkeypatch, told="ሰላም ነው", gemini=None, whisper=None)
    monkeypatch.setattr(live_turn, "english_said", hang)
    monkeypatch.setattr(live_turn, "_ENGLISH_WAIT_SECONDS", 0.01)
    text, _ = await live_turn.transcribe(_call(monkeypatch), _ask())
    assert text == "ሰላም ነው"
