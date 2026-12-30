"""English said in an Amharic live talk call.

Once Amharic is in the chat its call is listened to in Amharic (``LiveCall.note``), and told so
Gemini wrote short English in Ethiopic letters ("Not much" as "ኖት ማች") or put it into Amharic,
turn after turn (2026-12-29). Left to find the language itself it wrote English right, but
Amharic wrong. So the clip is read twice more, by two companies' transcribers told nothing: only
a clip that is English is written with the same words by both. Of 20 short Amharic clips three
were, two of them one word ("አዎ" as "Oh"), so one word is never taken for English.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from app.core.aio import gather_or_cancel
from app.core.config import Settings
from app.gateways import mock_llm, transcription_gateway
from app.modules.speech import service
from app.modules.speech.transcript_validation import compressed_size, sanitize_transcript

_ENGLISH = frozenset({"en"})
_FEWEST_WORDS = 2


def _words(text: str | None) -> list[str]:
    return re.findall(r"\w+", (text or "").lower())


async def english_said(
    settings: Settings, audio: bytes, *, filename: str, on_spend: Callable[[float], None]
) -> str | None:
    """The clip's words when it is English, else None."""
    if mock_llm.should_mock_llm(settings):
        return None
    size = compressed_size(audio)

    async def read(route: service.SttRoute, heard_in: frozenset[str] | None) -> str | None:
        on_spend(service.clip_spend(route, size))
        return await transcription_gateway.transcribe_via_openrouter(
            settings,
            audio,
            filename=filename,
            model=service.resolve_stt_model(settings, route.alias),
            heard_in=heard_in,
        )

    whisper, gemini = await gather_or_cancel(
        read(service.WHISPER_ROUTE, _ENGLISH), read(service.GEMINI_ROUTE, None)
    )
    words = _words(gemini)
    if len(words) < _FEWEST_WORDS or words != _words(whisper):
        return None
    return sanitize_transcript(gemini or "", audio_size=size) or None
