"""Gemini text-to-speech HTTP calls (provider boundary): Listen and live talk in Russian,
Turkish and Amharic, and the backup voice when Kokoro fails.

Gemini's voices are read through OpenRouter (``POST /api/v1/audio/speech``, the speech request
Kokoro uses too), with ``OPENROUTER_API_KEY``: no Google key (owner, 2026-12-18). Asked for
``pcm``, OpenRouter streams raw 16-bit PCM, 24 kHz mono, as it is made: the first audio came
0.46-0.52 s after the ask and a 6 s Amharic sentence was whole in 1.3-1.4 s; asked for ``wav``
it answered only once the clip was done, after 2.6 s (measured 2026-12-18; Google directly
was 0.35 s to first audio on 2026-12-15). MP3 it does not offer for Gemini. The PCM is made
into one WAV clip, the form the phone plays.

Gemini's clips ran about 12 dB louder than Kokoro's (RMS -14.6 against -26.3 dBFS on the
same sentence, 2026-12-15), so they are turned down by that much: a reply whose clips
switch engine, or a language switch, keeps one loudness. The key stays on the server.
"""

from __future__ import annotations

import asyncio
import io
import logging
import wave

import numpy as np

from app.core.config import Settings
from app.core.log_text import log_safe
from app.gateways.http_client import get_pooled_client
from app.gateways.openrouter_privacy import provider_preferences
from app.gateways.provider_errors import error_codes

logger = logging.getLogger(__name__)

_OPENROUTER_SPEECH_URL = "https://openrouter.ai/api/v1/audio/speech"
# A live talk sentence or a Listen clip (about 150 characters, some 10 s of audio) took
# 1.3-2 s whole; a try is cut off here and the backup reads the clip.
_TTS_TIMEOUT = 12.0
_SAMPLE_RATE = 24_000
_SAMPLE_WIDTH = 2
# Turned down to Kokoro's loudness (module docstring): -12 dB.
GAIN_DB = -12.0
_GAIN = 10 ** (GAIN_DB / 20)
# Only Google serves Gemini's voices; no data collection, as for every OpenRouter call.
_PROVIDER = provider_preferences()


def pcm_to_wav(pcm: bytes, *, sample_rate: int = _SAMPLE_RATE) -> bytes:
    """16-bit mono PCM as a WAV file."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(_SAMPLE_WIDTH)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return buf.getvalue()


def with_gain(pcm: bytes, gain: float = _GAIN) -> bytes:
    """16-bit little-endian PCM scaled by ``gain``, clipped to the sample range."""
    usable = len(pcm) - len(pcm) % _SAMPLE_WIDTH
    samples = np.frombuffer(pcm[:usable], dtype="<i2").astype(np.float32) * gain
    return bytes(np.clip(samples, -32768, 32767).astype("<i2").tobytes())


def voice_name(voice: str) -> str:
    """The prebuilt voice's name as Gemini takes it: "kore" -> "Kore"."""
    return voice[:1].upper() + voice[1:].lower()


def _payload(text: str, *, model: str, voice: str) -> dict[str, object]:
    return {
        "model": model,
        "input": text,
        "voice": voice_name(voice),
        "response_format": "pcm",
        "provider": _PROVIDER,
    }


async def _stream_pcm(settings: Settings, text: str, *, model: str, voice: str) -> bytes | None:
    client = get_pooled_client(_TTS_TIMEOUT)
    pcm = bytearray()
    async with client.stream(
        "POST",
        _OPENROUTER_SPEECH_URL,
        headers={
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "Content-Type": "application/json",
        },
        json=_payload(text, model=model, voice=voice),
    ) as response:
        if response.status_code >= 400:
            await response.aread()
            logger.warning(
                "Gemini TTS failed model=%s status=%s error=%s",
                log_safe(model),
                response.status_code,
                error_codes(response),
            )
            return None
        content_type = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
        if content_type == "application/json" or content_type.startswith("text/"):
            # An error sent with a 200: played as PCM it was noise, and no backup was tried
            # (review of #3111). The raw PCM's own type is not certain, so only these go.
            logger.warning("Gemini TTS answered %s model=%s", content_type, log_safe(model))
            return None
        async for chunk in response.aiter_bytes():
            pcm += chunk
    return bytes(pcm)


async def synthesize_via_gemini(
    settings: Settings, text: str, *, model: str, voice: str
) -> tuple[bytes, str] | None:
    """WAV audio of ``text`` read by ``model`` in the prebuilt ``voice``, at Kokoro's
    loudness; None on any failure."""
    if not settings.openrouter_api_key:
        return None
    try:
        async with asyncio.timeout(_TTS_TIMEOUT):
            pcm = await _stream_pcm(settings, text, model=model, voice=voice)
    except Exception as exc:
        logger.warning(
            "Gemini TTS failed model=%s chars=%s error=%s",
            log_safe(model),
            len(text),
            type(exc).__name__,
        )
        return None
    if not pcm:
        if pcm is not None:
            logger.warning("Gemini TTS returned no audio model=%s", log_safe(model))
        return None
    return pcm_to_wav(with_gain(pcm)), "audio/wav"
