"""Gemini text-to-speech HTTP calls (provider boundary): Listen and live talk in Russian,
Turkish and Amharic, and the backup voice when Kokoro fails.

``POST /v1beta/models/{model}:streamGenerateContent?alt=sse`` with ``responseModalities:
["AUDIO"]`` answers with server-sent events whose parts carry raw 16-bit PCM, 24 kHz mono
(``audio/l16; rate=24000; channels=1``), base64-encoded. The first chunk came about 0.35 s
after the ask and the audio was made about 7x faster than real time (measured 2026-12-15).
The chunks are joined into one WAV clip, the form the phone plays.

Gemini's clips ran about 12 dB louder than Kokoro's (RMS -14.6 against -26.3 dBFS on the
same sentence, 2026-12-15), so they are turned down by that much: a reply whose clips
switch engine, or a language switch, keeps one loudness. The key (``GEMINI_API_KEY``)
stays on the server and goes in a header, never in the URL.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import io
import json
import logging
import wave

import numpy as np

from app.core.config import Settings
from app.core.log_text import log_safe
from app.gateways.http_client import get_pooled_client

logger = logging.getLogger(__name__)

_GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent"
)
# A live talk sentence or a Listen clip (about 150 characters, some 10 s of audio) took
# 1-1.5 s whole; a try is cut off here and the backup reads the clip.
_TTS_TIMEOUT = 12.0
_SAMPLE_RATE = 24_000
_SAMPLE_WIDTH = 2
# Turned down to Kokoro's loudness (module docstring): -12 dB.
GAIN_DB = -12.0
_GAIN = 10 ** (GAIN_DB / 20)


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


def _payload(text: str, voice: str) -> dict[str, object]:
    return {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name(voice)}}
            },
        },
    }


def pcm_of_event(data: str) -> bytes:
    """The audio one server-sent event carries (``data:`` already stripped); b"" for none."""
    try:
        event = json.loads(data)
    except ValueError:
        return b""
    pcm = bytearray()
    for candidate in event.get("candidates", []) if isinstance(event, dict) else []:
        for part in (candidate.get("content") or {}).get("parts", []):
            inline = part.get("inlineData") if isinstance(part, dict) else None
            if not isinstance(inline, dict):
                continue
            try:
                pcm += base64.b64decode(inline.get("data") or "", validate=True)
            except (binascii.Error, ValueError):
                continue
    return bytes(pcm)


async def _stream_pcm(settings: Settings, text: str, *, model: str, voice: str) -> bytes | None:
    client = get_pooled_client(_TTS_TIMEOUT)
    pcm = bytearray()
    async with client.stream(
        "POST",
        _GEMINI_URL.format(model=model),
        params={"alt": "sse"},
        headers={"x-goog-api-key": settings.gemini_api_key, "Content-Type": "application/json"},
        json=_payload(text, voice),
    ) as response:
        if response.status_code >= 400:
            body = (await response.aread())[:500]
            logger.warning(
                "Gemini TTS failed model=%s status=%s body=%s",
                log_safe(model),
                response.status_code,
                log_safe(body.decode("utf-8", "replace")),
            )
            return None
        async for line in response.aiter_lines():
            if line.startswith("data:"):
                pcm += pcm_of_event(line[5:].strip())
    return bytes(pcm)


async def synthesize_via_gemini(
    settings: Settings, text: str, *, model: str, voice: str
) -> tuple[bytes, str] | None:
    """WAV audio of ``text`` read by ``model`` in the prebuilt ``voice``, at Kokoro's
    loudness; None on any failure."""
    if not settings.gemini_api_key:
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
