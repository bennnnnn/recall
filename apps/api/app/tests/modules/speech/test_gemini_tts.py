"""Gemini TTS, read through OpenRouter: its streamed PCM joined into one WAV clip, at
Kokoro's loudness; and which engine reads each language (one setting per language), with its
backups."""

from __future__ import annotations

import io
import json
import wave
from collections.abc import AsyncIterator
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


def _client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_gemini_joins_openrouters_streamed_pcm_into_a_quieter_wav() -> None:
    loud = np.full(240, 16000, dtype="<i2").tobytes()
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        # Streamed in pieces, one of them splitting a sample.
        return httpx.Response(
            200, stream=httpx.ByteStream(loud), headers={"content-type": "audio/pcm"}
        )

    settings = Settings(openrouter_api_key="k")
    with patch.object(gemini, "get_pooled_client", lambda _t: _client(handler)):
        result = await gemini.synthesize_via_gemini(
            settings, "Hello.", model="google/gemini-3.8-flash-lite-tts", voice="kore"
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
    # OpenRouter's speech request: the key in a header, never the URL; raw PCM, which it
    # streams (its WAV waits for the whole clip); the voice by its Gemini name.
    assert seen["url"] == "https://openrouter.ai/api/v1/audio/speech"
    assert seen["auth"] == "Bearer k"
    body = seen["body"]
    assert (body["model"], body["voice"], body["response_format"]) == (
        "google/gemini-3.8-flash-lite-tts",
        "Kore",
        "pcm",
    )
    assert body["provider"]["data_collection"] == "deny"


@pytest.mark.parametrize("status", [400, 429, 500])
async def test_gemini_failure_is_none(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text="{}")

    with patch.object(gemini, "get_pooled_client", lambda _t: _client(handler)):
        result = await gemini.synthesize_via_gemini(
            Settings(openrouter_api_key="k"), "Hi.", model="m", voice="kore"
        )
    assert result is None


async def test_a_streamed_gemini_error_is_logged_by_its_codes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The error arrives unread, as a stream; its message echoes the text to speak."""

    async def body() -> AsyncIterator[bytes]:
        yield b'{"error": {"code": 400, "message": "cannot say: Sara is ill", '
        yield b'"metadata": {"provider_name": "Google AI Studio"}}}'

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, content=body())

    with patch.object(gemini, "get_pooled_client", lambda _t: _client(handler)):
        result = await gemini.synthesize_via_gemini(
            Settings(openrouter_api_key="k"), "Sara is ill", model="m", voice="kore"
        )
    assert result is None
    assert "code=400 provider_name=Google AI Studio" in caplog.text
    assert "Sara" not in caplog.text


@pytest.mark.parametrize("content_type", ["application/json", "text/plain; charset=utf-8"])
async def test_gemini_error_sent_with_a_200_is_none(content_type: str) -> None:
    """An error body played as PCM was noise, and no backup engine was tried (#3111)."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = b'{"error": {"message": "overloaded"}}'
        return httpx.Response(200, content=body, headers={"content-type": content_type})

    with patch.object(gemini, "get_pooled_client", lambda _t: _client(handler)):
        result = await gemini.synthesize_via_gemini(
            Settings(openrouter_api_key="k"), "Hi.", model="m", voice="kore"
        )
    assert result is None


async def test_gemini_with_no_audio_is_none() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"")

    with patch.object(gemini, "get_pooled_client", lambda _t: _client(handler)):
        result = await gemini.synthesize_via_gemini(
            Settings(openrouter_api_key="k"), "Hi.", model="m", voice="kore"
        )
    assert result is None


async def test_gemini_without_a_key_asks_nothing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request without a key")

    with patch.object(gemini, "get_pooled_client", lambda _t: _client(handler)):
        result = await gemini.synthesize_via_gemini(
            Settings(openrouter_api_key=""), "Hi.", model="m", voice="k"
        )
        assert result is None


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


def _tone(seconds: float) -> bytes:
    return np.full(int(24_000 * seconds), 16_000, dtype="<i2").tobytes()


def _hush(seconds: float) -> bytes:
    return b"\0\0" * int(24_000 * seconds)


def _frames(wav: bytes) -> int:
    with wave.open(io.BytesIO(wav)) as clip:
        return clip.getnframes()


async def test_a_reading_is_handed_on_at_its_rests() -> None:
    """The first rest past 0.6 s, then past three more; none of the audio is lost."""
    word = _tone(0.7) + _hush(0.1) + _tone(0.5)  # a held consonant is no rest
    pcm = _tone(0.3) + _hush(0.2) + word + _hush(0.3) + _tone(3.5) + _hush(0.2) + _tone(1.0)
    got: list[bytes] = []

    async def on_piece(audio: bytes, content_type: str) -> None:
        assert content_type == "audio/wav"
        got.append(audio)

    pieces = gemini.SaidPieces(on_piece)
    for at in range(0, len(pcm), 4_099):  # chunks that split a sample
        await pieces.feed(pcm[at : at + 4_099])
    lengths = [_frames(piece) / 24_000 for piece in got]
    assert lengths == [pytest.approx(1.9, abs=0.05), pytest.approx(3.8, abs=0.05)]
    assert sum(map(_frames, got)) + len(pieces.left()) // 2 == len(pcm) // 2


async def test_a_voice_that_fails_midway_says_so() -> None:
    class Dropped(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield _tone(1.2) + _hush(0.3)
            raise httpx.ReadError("dropped")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=Dropped(), headers={"content-type": "audio/pcm"})

    async def on_piece(audio: bytes, content_type: str) -> None:
        return None

    with (
        patch.object(gemini, "get_pooled_client", lambda _t: _client(handler)),
        pytest.raises(gemini.PartlySaidError),
    ):
        await gemini.synthesize_via_gemini(
            Settings(openrouter_api_key="k"), "Hello.", model="m", voice="kore", on_piece=on_piece
        )


async def test_silence_after_the_last_word_is_no_clip() -> None:
    pcm = _tone(1.0) + _hush(0.4)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, stream=httpx.ByteStream(pcm), headers={"content-type": "audio/pcm"}
        )

    got: list[bytes] = []

    async def on_piece(audio: bytes, content_type: str) -> None:
        got.append(audio)

    with patch.object(gemini, "get_pooled_client", lambda _t: _client(handler)):
        result = await gemini.synthesize_via_gemini(
            Settings(openrouter_api_key="k"), "Hello.", model="m", voice="kore", on_piece=on_piece
        )
    assert (len(got), result) == (1, (b"", "audio/wav"))
