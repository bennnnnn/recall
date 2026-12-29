"""OpenRouter speech-to-text HTTP call (provider boundary): the recorded clip's transcript.

``POST /api/v1/audio/transcriptions`` takes the clip as base64 JSON (``input_audio``) and
answers ``{"text", "usage": {"seconds", "cost"}}``. Live dictation is not here: it streams to
OpenAI over WebRTC (``openai_speech_gateway``).
"""

from __future__ import annotations

import base64
import logging

from app.core.config import Settings
from app.core.log_text import log_safe
from app.gateways.http_client import get_pooled_client
from app.gateways.openrouter_privacy import provider_preferences
from app.gateways.provider_errors import error_codes
from app.gateways.speech_gateway import audio_format_from_filename

logger = logging.getLogger(__name__)

_OPENROUTER_TRANSCRIBE_URL = "https://openrouter.ai/api/v1/audio/transcriptions"
# The pooled client's own limit; ``speech.service`` holds each try to far less (its route
# deadline), so a hanging host still leaves the OpenAI fallback time before the phone gives up.
_TRANSCRIBE_TIMEOUT = 30.0
# The Whisper models OpenRouter lists for /audio/transcriptions: the only models an
# operator override may name (``speech.service.resolve_stt_model``).
_WHISPER_MODELS = frozenset(
    {"openai/whisper-large-v3-turbo", "openai/whisper-large-v3", "openai/whisper-1"}
)


def can_transcribe_with(model: str) -> bool:
    """Whether ``model`` is one of OpenRouter's Whisper models this gateway sends."""
    return model.strip() in _WHISPER_MODELS


def _payload(
    model: str,
    audio_bytes: bytes,
    audio_format: str,
    *,
    with_language: bool,
    language: str | None = None,
) -> dict[str, object]:
    # No ``language``: Whisper writes the clip in the language it is told, so a code that is
    # not the one spoken translates it. Russian told "en" came back as English, and a Spanish
    # reply's audio too; told nothing, Whisper wrote Spanish, Russian, Turkish, Hindi and
    # one-word English ("Good.", "Yes.") as spoken (2026-12-01). The app's language only
    # chooses Whisper for the clip (``speech.service.STT_ROUTES``). Gemini 3.5 Transcribe
    # never translated, but told "en" wrote an Amharic clip in Latin letters; told nothing it
    # wrote all seven app languages as spoken (2026-12-18). Short Amharic sentences it then wrote
    # in Arabic, Urdu or Romanian (1 of 8 right; told "am", 8 of 8, and English stayed English,
    # 2026-12-29), but Arabic, Hindi and Swahili told "am" came back in Ethiopic: ``language``
    # is given only for a user known to speak it (``speech.service.GEMINI_TOLD``).
    payload: dict[str, object] = {
        "model": model,
        "input_audio": {
            "data": base64.b64encode(audio_bytes).decode("ascii"),
            "format": audio_format,
        },
        "provider": provider_preferences(),
    }
    if language is not None:
        payload["language"] = language
    if with_language:
        # Whisper's verbose answer adds the language it heard (``language``, a code).
        payload["response_format"] = "verbose_json"
    return payload


def _heard_elsewhere(data: dict[str, object], heard_in: frozenset[str] | None) -> str | None:
    """The language Whisper says it heard, when it is not one of ``heard_in``; else None."""
    heard = str(data.get("language") or "").strip().lower()
    if heard_in is None or not heard or heard in heard_in:
        return None
    return heard


async def transcribe_via_openrouter(
    settings: Settings,
    audio_bytes: bytes,
    *,
    filename: str,
    model: str,
    heard_in: frozenset[str] | None = None,
    language: str | None = None,
) -> str | None:
    """The clip's transcript, in the language spoken ("" for silence), or None when the
    provider failed. Whisper and Gemini detect the language themselves (``_payload``), but for
    a ``language`` the caller knows the user speaks.

    ``heard_in``, for a Whisper model: the languages it writes right. A clip it says is in
    another is None, a failure, so the next route reads it: an Amharic sentence, said with the
    app in English, came back in Latin letters labelled Swahili (S23, 2026-12-18)."""
    heard_in = heard_in if can_transcribe_with(model) else None
    audio_format = audio_format_from_filename(filename)
    try:
        client = get_pooled_client(_TRANSCRIBE_TIMEOUT)

        response = await client.post(
            _OPENROUTER_TRANSCRIBE_URL,
            headers={
                "Authorization": f"Bearer {settings.openrouter_api_key}",
                "Content-Type": "application/json",
            },
            json=_payload(
                model,
                audio_bytes,
                audio_format,
                with_language=heard_in is not None,
                language=language,
            ),
        )
        if response.status_code >= 400:
            logger.warning(
                "OpenRouter transcription failed model=%s format=%s size=%s status=%s error=%s",
                log_safe(model),
                audio_format,
                len(audio_bytes),
                response.status_code,
                error_codes(response),
            )
        response.raise_for_status()
        data = response.json()
        text = str(data.get("text") or "").strip()
        elsewhere = _heard_elsewhere(data, heard_in) if text else None
        if elsewhere is not None:
            logger.info(
                "OpenRouter transcription heard a language it does not read model=%s language=%s",
                log_safe(model),
                log_safe(elsewhere),
            )
            return None
        if not text:
            logger.info(
                "OpenRouter transcription heard no speech model=%s format=%s size=%s",
                log_safe(model),
                audio_format,
                len(audio_bytes),
            )
        # Empty string is a successful silence result. None is reserved for
        # HTTP/provider failures so the router can 502 only those.
        return text
    except Exception:
        logger.exception(
            "Speech transcription failed model=%s format=%s size=%s",
            log_safe(model),
            audio_format,
            len(audio_bytes),
        )
        return None
