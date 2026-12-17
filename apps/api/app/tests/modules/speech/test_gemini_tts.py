"""Gemini TTS: its streamed PCM joined into one WAV clip, at Kokoro's loudness; and which
engine reads each language (one setting per language), with its backups."""

from __future__ import annotations

import base64
import io
import json
import wave
from typing import Any
from unittest.mock import patch

import httpx
import numpy as np
import pytest

from app.core.config import Settings
from app.gateways import gemini_speech_gateway as gemini
from app.models import model_catalog

_KOKORO = "speech-tts-kokoro-model"
_LITE = "speech-tts-gemini-lite-model"
_FLASH = "speech-tts-gemini-model"


def _event(pcm: bytes) -> str:
    part = {
        "inlineData": {"mimeType": "audio/l16; rate=24000", "data": base64.b64encode(pcm).decode()}
    }
    return "data: " + json.dumps({"candidates": [{"content": {"parts": [part]}}]})


def _client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_gemini_joins_streamed_pcm_into_a_quieter_wav() -> None:
    loud = np.full(240, 16000, dtype="<i2").tobytes()
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-goog-api-key")
        seen["body"] = json.loads(request.content)
        body = "\n\n".join([_event(loud[:240]), _event(loud[240:]), "data: {}"])
        return httpx.Response(200, text=body)

    settings = Settings(gemini_api_key="k")
    with patch.object(gemini, "get_pooled_client", lambda _t: _client(handler)):
        result = await gemini.synthesize_via_gemini(
            settings, "Hello.", model="gemini-3.8-flash-lite-tts", voice="kore"
        )
    assert result is not None
    audio, content_type = result
    assert content_type == "audio/wav"
    with wave.open(io.BytesIO(audio)) as clip:
        assert (clip.getframerate(), clip.getnchannels(), clip.getsampwidth()) == (24000, 1, 2)
        samples = np.frombuffer(clip.readframes(clip.getnframes()), dtype="<i2")
    assert len(samples) == 240
    # Turned down 12 dB: a quarter of the amplitude.
    assert int(samples[0]) == pytest.approx(16000 * 10 ** (-12 / 20), abs=1)
    # The key goes in a header, never the URL; the voice by its Gemini name.
    assert "k" not in seen["url"].split("?")[1] and seen["key"] == "k"
    assert ":streamGenerateContent" in seen["url"] and "alt=sse" in seen["url"]
    voice = seen["body"]["generationConfig"]["speechConfig"]["voiceConfig"]
    assert voice["prebuiltVoiceConfig"]["voiceName"] == "Kore"


@pytest.mark.parametrize("status", [400, 429, 500])
async def test_gemini_failure_is_none(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text="{}")

    with patch.object(gemini, "get_pooled_client", lambda _t: _client(handler)):
        result = await gemini.synthesize_via_gemini(
            Settings(gemini_api_key="k"), "Hi.", model="m", voice="kore"
        )
    assert result is None


async def test_gemini_without_a_key_asks_nothing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request without a key")

    with patch.object(gemini, "get_pooled_client", lambda _t: _client(handler)):
        assert await gemini.synthesize_via_gemini(Settings(), "Hi.", model="m", voice="k") is None


def test_gain_clips_to_the_sample_range() -> None:
    pcm = np.array([32767, -32768, 100], dtype="<i2").tobytes()
    louder = np.frombuffer(gemini.with_gain(pcm, 2.0), dtype="<i2")
    assert list(louder) == [32767, -32768, 200]


@pytest.mark.parametrize(
    "language, chain",
    [
        ("en", (_KOKORO, _LITE, _FLASH)),
        ("hi", (_KOKORO, _LITE, _FLASH)),
        ("ru", (_LITE, _FLASH)),
        ("am", (_LITE, _FLASH)),
        ("tr", (_LITE, _FLASH)),
        (None, (_LITE, _FLASH)),
        ("de", (_LITE, _FLASH)),
    ],
)
def test_read_aloud_routes_each_language_with_its_backups(
    language: str | None, chain: tuple[str, ...]
) -> None:
    assert model_catalog.read_aloud_aliases(language) == chain


def test_one_setting_moves_a_language_to_another_engine() -> None:
    engines = {**Settings().speech_tts_engine_by_language, "en": _LITE}
    with patch(
        "app.core.config.get_settings", return_value=Settings(speech_tts_engine_by_language=engines)
    ):
        assert model_catalog.read_aloud_aliases("en") == (_LITE, _FLASH)
        assert model_catalog.read_aloud_aliases("es")[0] == _KOKORO


def test_every_engine_setting_names_a_voice_model() -> None:
    settings = Settings()
    for alias in (
        *settings.speech_tts_engine_by_language.values(),
        settings.speech_tts_engine_default,
    ):
        assert model_catalog.get(alias).usd_per_m_chars is not None
