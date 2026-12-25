"""Direct OpenAI recorded-clip transcription HTTP calls (provider boundary).

The clip goes here for the languages Whisper reads badly (``speech.service``); Whisper on
OpenRouter is ``transcription_gateway``.
"""

from __future__ import annotations

import logging
from pathlib import Path

import httpx

from app.core.config import Settings
from app.core.log_text import log_safe
from app.gateways.http_client import get_pooled_client
from app.gateways.provider_errors import error_codes

logger = logging.getLogger(__name__)

_OPENAI_TRANSCRIBE_URL = "https://api.openai.com/v1/audio/transcriptions"
_TRANSCRIBE_TIMEOUT = 20.0

_AUDIO_FORMAT_BY_SUFFIX: dict[str, str] = {
    ".m4a": "m4a",
    ".mp3": "mp3",
    ".mp4": "m4a",
    ".wav": "wav",
    ".webm": "webm",
    ".flac": "flac",
    ".caf": "m4a",
    ".3gp": "m4a",
}


def audio_format_from_filename(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    return _AUDIO_FORMAT_BY_SUFFIX.get(suffix, suffix.lstrip(".") or "m4a")


def stt_language_code(language: str | None) -> str | None:
    """``language`` (a locale such as ``pt-BR``) as the ISO-639-1 code OpenAI's
    transcription takes, or None when it names none."""
    raw = (language or "").strip().lower().replace("_", "-")
    if not raw:
        return None
    primary = raw.split("-", 1)[0]
    if len(primary) == 2 and primary.isalpha():
        return primary
    return None


# The app's languages by code, for a prompt that names one OpenAI takes no code for.
_LANGUAGE_NAMES: dict[str, str] = {
    "am": "Amharic",
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "hi": "Hindi",
    "pt": "Portuguese",
    "ru": "Russian",
    "tr": "Turkish",
}
# Codes an OpenAI transcriber refused ("Language code 'am' is not recognized", "Invalid
# value: 'am'"): one memory for every voice path (the recorded clip, live dictation, live
# talk's own words), so each names that language in its prompt instead of sending a code
# that fails. A process cache that only grows; it holds no user's data.
_REFUSED_LANGUAGES: set[str] = set()


def stt_language_name(code: str | None) -> str | None:
    """The English name of one of the app's languages, by its ISO-639-1 code."""
    return _LANGUAGE_NAMES.get((code or "").strip().lower())


def stt_language_hint(language: str | None) -> tuple[str | None, str]:
    """How a transcription names the app's language: the ISO code to send, or, for a code
    OpenAI refused, None and a prompt sentence naming the language ("" when there is none)."""
    code = stt_language_code(language)
    if not code:
        return None, ""
    if code not in _REFUSED_LANGUAGES:
        return code, ""
    name = stt_language_name(code)
    return None, f"The speaker speaks {name}: write it in {name}'s own script." if name else ""


def mark_stt_language_refused(code: str) -> None:
    """OpenAI refused this code: every voice path names the language from now on."""
    _REFUSED_LANGUAGES.add(code)


def _transcription_payload(model: str, language: str | None) -> dict[str, str]:
    """The recorded clip's request: the app's language as ``language``, a hint and never a
    forced one, and no prompt naming a language.

    gpt-4o-mini-transcribe told the app's code wrote what was spoken: Spanish, Russian and
    English clips each told a wrong code ("en", "hi", "es", "ru") came back as spoken, never
    translated, and one-word English told nothing once came back as Chinese ("Good." as
    "好的"), told "en" as "Good." (2026-12-01). A prompt naming the language does translate:
    gpt-4o-transcribe prompted to write Amharic in Ethiopic wrote spoken "Yes, please" in
    Amharic, and told nothing wrote Amharic in Ethiopic itself. So a code OpenAI refused
    (``am``) is sent as nothing, where live dictation and live talk name it in their prompt
    (``stt_language_hint``)."""
    payload: dict[str, str] = {"model": model.removeprefix("openai/"), "response_format": "json"}
    code, _named = stt_language_hint(language)
    if code:
        payload["language"] = code
    return payload


async def transcribe_via_openai(
    settings: Settings,
    audio_bytes: bytes,
    *,
    filename: str,
    model: str,
    language: str | None = None,
) -> str | None:
    audio_format = audio_format_from_filename(filename)
    payload = _transcription_payload(model, language)
    try:
        client = get_pooled_client(_TRANSCRIBE_TIMEOUT)

        async def post(data: dict[str, str]) -> httpx.Response:
            return await client.post(
                _OPENAI_TRANSCRIBE_URL,
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                data=data,
                files={"file": (Path(filename).name, audio_bytes)},
            )

        response = await post(payload)
        refused = payload.get("language")
        if response.status_code == 400 and refused and "language" in response.text:
            # Amharic's "am" came back 400 and every Amharic dictation failed.
            # The code is never logged: it came from the phone.
            logger.warning("OpenAI transcription refused the language; sending none")
            mark_stt_language_refused(refused)
            response = await post(_transcription_payload(model, language))
        if response.status_code >= 400:
            logger.warning(
                "OpenAI transcription failed model=%s format=%s size=%s status=%s error=%s",
                log_safe(model),
                audio_format,
                len(audio_bytes),
                response.status_code,
                error_codes(response),
            )
        response.raise_for_status()
        data = response.json()
        text = str(data.get("text") or "").strip()
        if not text:
            logger.info(
                "OpenAI transcription heard no speech model=%s format=%s size=%s",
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
