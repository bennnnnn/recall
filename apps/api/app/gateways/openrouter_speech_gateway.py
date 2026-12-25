"""OpenRouter text-to-speech HTTP calls (provider boundary): Listen's Kokoro voices.

``POST /api/v1/audio/speech`` is OpenAI's speech request with OpenRouter's ``provider``
routing (OpenRouter's API reference, "Create speech"): it answers with the audio bytes,
``audio/mpeg`` for ``mp3``, the format the phone plays from every engine. It is billed by the
character read; the response's ``X-Generation-Id`` names the call in OpenRouter's log.
"""

from __future__ import annotations

import asyncio
import logging

from app.core.blocking import run_blocking
from app.core.config import Settings
from app.core.log_text import log_safe
from app.gateways.http_client import get_pooled_client
from app.gateways.mp3_stream import with_one_header_frame
from app.gateways.openrouter_privacy import provider_preferences
from app.gateways.provider_errors import error_codes

logger = logging.getLogger(__name__)

_OPENROUTER_SPEECH_URL = "https://openrouter.ai/api/v1/audio/speech"
# A clip is about 150 characters (the phone's ``ttsLead.ts``): Kokoro answered one in about
# half a second (2026-11-24). A clip waits at most this long a try; after a second failed try
# the language's backup engine (``ROUTING.read_aloud``) plays it and the rest of the reading
# (``ListenReading``), so a hang delays one clip, not every one.
_TTS_TIMEOUT = 6.0
# DeepInfra serves Kokoro at $0.99 per 1M characters, Together at $4: ask DeepInfra first,
# and let OpenRouter fall back to Together when DeepInfra is down.
_PROVIDER = provider_preferences(order=["deepinfra"], allow_fallbacks=True)


async def synthesize_via_openrouter(
    settings: Settings,
    text: str,
    *,
    model: str,
    voice: str,
) -> tuple[bytes, str] | None:
    """MP3 audio of ``text`` read by ``model`` in ``voice``; None on any failure."""
    payload: dict[str, object] = {
        "model": model,
        "input": text,
        "voice": voice,
        "response_format": "mp3",
        "provider": _PROVIDER,
    }
    try:
        async with asyncio.timeout(_TTS_TIMEOUT):
            response = await get_pooled_client(_TTS_TIMEOUT).post(
                _OPENROUTER_SPEECH_URL,
                headers={
                    "Authorization": f"Bearer {settings.openrouter_api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
        if response.status_code >= 400:
            logger.warning(
                "OpenRouter TTS failed model=%s status=%s error=%s",
                log_safe(model),
                response.status_code,
                error_codes(response),
            )
            return None
        content_type = (response.headers.get("content-type") or "").split(";")[0].strip()
        if not response.content or not content_type.startswith("audio/"):
            logger.warning(
                "OpenRouter TTS returned no audio model=%s type=%s",
                log_safe(model),
                log_safe(content_type),
            )
            return None
        # One MP3 per sentence, joined: one header counts them all (mp3_stream.py). Its
        # checksums read every byte, off the event loop (a long clip takes tens of ms).
        audio = (
            await run_blocking("audio", with_one_header_frame, response.content)
            if content_type == "audio/mpeg"
            else response.content
        )
        return audio, content_type
    except Exception:
        logger.exception("OpenRouter TTS failed model=%s chars=%s", log_safe(model), len(text))
        return None
