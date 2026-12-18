"""A voice says its name when the user picks it in Settings → Voice: "Hi, I'm Heart."

The clip is spoken by the engine that will really speak that voice in the app's language,
in Listen and in live talk (Kokoro on OpenRouter, or Gemini TTS for Russian, Turkish and
Amharic), never by a fallback in another voice.

Each (kind, voice, language) clip is made once and kept in Redis for every user. A preview is
not Listen: it takes none of the day's Listen tokens, only a per-minute rate limit.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
from collections.abc import Callable
from typing import Literal

from redis.asyncio import Redis

from app.core.config import Settings
from app.models import model_catalog
from app.models.voice_catalog import voices_of
from app.modules.speech.service import speak_with

logger = logging.getLogger(__name__)

PreviewKind = Literal["reply"]
# Bump to make every kept clip again (a new phrase, a new model).
_CACHE_VERSION = 2
_CACHE_TTL_SECONDS = 30 * 24 * 3600
# The line a voice says, by app language: the voice's name is not translated.
_PHRASES = {
    "en": "Hi, I'm {name}.",
    "es": "Hola, soy {name}.",
    "fr": "Bonjour, je suis {name}.",
    "pt": "Olá, eu sou {name}.",
    "ru": "Привет, я {name}.",
    "tr": "Merhaba, ben {name}.",
    "am": "ሰላም፣ እኔ {name} ነኝ።",
    "hi": "नमस्ते, मैं {name} हूँ।",
}


class UnknownVoiceError(ValueError):
    """A voice the engine for this kind and language does not have."""


def voice_name(voice: str) -> str:
    """ "af_heart" -> "Heart", "kore" -> "Kore": the name the phone shows."""
    name = voice.split("_", 1)[1] if "_" in voice else voice
    return name[:1].upper() + name[1:]


def preview_line(voice: str, language: str) -> str:
    return _PHRASES.get(language, _PHRASES["en"]).format(name=voice_name(voice))


def preview_engine(kind: PreviewKind, voice: str, language: str) -> str:
    """The catalog alias that speaks ``voice`` for ``kind`` in ``language``; raises
    ``UnknownVoiceError`` for a voice it does not have."""
    alias = model_catalog.read_aloud_aliases(language)[0]
    if voice not in {candidate.id for candidate in voices_of(alias, language)}:
        raise UnknownVoiceError(voice)
    return alias


def _cache_key(kind: PreviewKind, voice: str, language: str) -> str:
    return f"speech_preview:v{_CACHE_VERSION}:{kind}:{voice}:{language}"


async def _kept(redis: Redis, key: str) -> tuple[bytes, str] | None:
    try:
        raw = await redis.get(key)
        if raw is None:
            return None
        data = json.loads(raw)
        return base64.b64decode(data["audio"], validate=True), str(data["content_type"])
    except (ValueError, KeyError, TypeError, binascii.Error):
        return None
    except Exception:
        logger.warning("Voice preview cache read failed", exc_info=True)
        return None


async def _keep(redis: Redis, key: str, audio: bytes, content_type: str) -> None:
    payload = json.dumps(
        {"audio": base64.b64encode(audio).decode("ascii"), "content_type": content_type}
    )
    try:
        await redis.set(key, payload, ex=_CACHE_TTL_SECONDS)
    except Exception:
        logger.warning("Voice preview cache write failed", exc_info=True)


async def _speak(settings: Settings, alias: str, text: str, voice: str) -> tuple[bytes, str] | None:
    if not getattr(settings, model_catalog.get(alias).api_key_field, ""):
        return None
    return await speak_with(settings, alias, text, voice)


async def voice_preview(
    settings: Settings,
    redis: Redis,
    *,
    kind: PreviewKind,
    voice: str,
    language: str,
    on_spend: Callable[[float], None] | None = None,
) -> tuple[bytes, str] | None:
    """The clip of ``voice`` saying its name, kept or made once; None when its engine fails
    (never another voice in its place). ``on_spend`` gets a made clip's estimated USD."""
    alias = preview_engine(kind, voice, language)
    key = _cache_key(kind, voice, language)
    kept = await _kept(redis, key)
    if kept is not None:
        return kept
    text = preview_line(voice, language)
    audio = await _speak(settings, alias, text, voice)
    if audio is None:
        return None
    await _keep(redis, key, *audio)
    price = model_catalog.get(alias).usd_per_m_chars
    if on_spend is not None and price is not None:
        on_spend(len(text) * price / 1_000_000)
    return audio
