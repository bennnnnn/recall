"""Speech-to-text and TTS product services (validation + mock; HTTP in gateways)."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from app.core.config import Settings
from app.core.log_text import log_safe
from app.gateways import (
    gemini_speech_gateway,
    mock_llm,
    openrouter_speech_gateway,
    speech_gateway,
    transcription_gateway,
)
from app.models import model_catalog
from app.models.model_catalog import openrouter_slug
from app.models.voice_catalog import voice_for
from app.modules.speech.schemas import SPEECH_MAX_AUDIO_BYTES, ListenReading
from app.modules.speech.spoken_text import without_emoji
from app.modules.speech.transcript_validation import compressed_size, sanitize_transcript
from app.services import model_health
from app.services.quota import spend as quota_spend
from app.services.text.text_language import lead_language

logger = logging.getLogger(__name__)

_MAX_TTS_CHARS = 4000
_MOCK_MP3_BYTES = b"\xff\xfb\x90\x00" + b"\x00" * 64

_STT_ALIAS = "speech-stt-model"
_STT_OPENAI_ALIAS = "speech-stt-openai-model"
_STT_OPENAI_LARGE_ALIAS = "speech-stt-openai-large-model"
_STT_GEMINI_ALIAS = "speech-stt-gemini-model"


@dataclass(frozen=True)
class ListenClip:
    """What played one Listen clip: the catalog alias, the language it was read in (None:
    unclear) and the call's estimated USD."""

    alias: str
    language: str | None
    usd: float

    @property
    def reading(self) -> ListenReading:
        """The voice the rest of the reading plays in: this clip's."""
        return ListenReading(alias=self.alias, language=self.language)


# Each model gets a second try at a clip before its backup reads it: a model's one-off
# failure must not switch a reading to another voice.
_TRIES_PER_MODEL = 2
# Every try of a clip ends within this, from the clip's first ask: the phone gives up on a clip
# at 60 s (``TTS_JSON_TIMEOUT_MS``) and asks again, so work past it is paid for and unheard.
# A provider that hangs gets no second try past it either.
LISTEN_CLIP_DEADLINE_SECONDS = 50.0


@dataclass(frozen=True)
class SttRoute:
    """One transcriber of the recorded clip: its catalog alias, the app languages it takes
    (None: any, and a clip with no language), the spend one clip is estimated at, and how
    long one try may take (None: whatever is left of ``STT_DEADLINE_SECONDS``)."""

    alias: str
    languages: frozenset[str] | None
    spend_usd: float
    try_seconds: float | None = None


# A clip's spend estimate: its route's (made for the largest upload) in proportion to its size,
# never under this share. Every live talk turn counted the largest upload's $0.025 against the
# user's daily ceiling, where a 2 s turn costs about $0.0002 (S23, 2026-12-18).
_SMALLEST_CLIP_SHARE = 0.02


def clip_spend(route: SttRoute, size: int) -> float:
    """The estimated cost of one clip of ``size`` bytes on ``route``."""
    return route.spend_usd * max(_SMALLEST_CLIP_SHARE, min(1.0, size / SPEECH_MAX_AUDIO_BYTES))


# The phone stops waiting for /speech/transcribe at 25 s (``features/speech/api.ts``): every
# try, a fallback included, ends by this, leaving the upload a few seconds.
STT_DEADLINE_SECONDS = 20.0


# Tried in order; a clip goes to every route that takes its language until one answers.
# Whisper read English and Spanish right and Amharic as garbage, and misspelt Hindi
# (2026-11-24): it takes only the languages below. Amharic goes to Gemini 3.5 Transcribe, the
# one of seven that wrote it right and in Ethiopic (2026-12-18), then to gpt-4o-transcribe,
# which writes Ethiopic too (mini writes Latin letters). gpt-4o-mini-transcribe takes the
# rest, a clip with no language, and any clip the routes before it failed.
_GEMINI_ROUTE = SttRoute(
    _STT_GEMINI_ALIAS,
    frozenset({"am"}),
    quota_spend.STT_GEMINI_SPEND_USD,
    # Clips of 5 to 7 s took 1.4 to 2.3 s (2026-12-18): a hang leaves the routes after it time.
    try_seconds=8.0,
)
_WHISPER_ROUTE = SttRoute(
    _STT_ALIAS,
    frozenset({"en", "es", "fr", "pt", "ru", "tr"}),
    quota_spend.STT_WHISPER_SPEND_USD,
    # A 43 s clip took at most 3.2 s (2026-11-24): a hanging host leaves OpenAI 12 s.
    try_seconds=8.0,
)
# The languages Gemini is told, not left to find: short Amharic it wrote as another language
# (``transcription_gateway._payload``).
GEMINI_TOLD = frozenset({"am"})
STT_ROUTES: tuple[SttRoute, ...] = (
    _WHISPER_ROUTE,
    _GEMINI_ROUTE,
    SttRoute(
        _STT_OPENAI_LARGE_ALIAS,
        frozenset({"am"}),
        quota_spend.STT_OPENAI_LARGE_SPEND_USD,
        # A 45 s Amharic clip took 5 s: mini still gets 8 s.
        try_seconds=12.0,
    ),
    SttRoute(_STT_OPENAI_ALIAS, None, quota_spend.STT_OPENAI_SPEND_USD),
)


def stt_routes_for(language: str | None) -> tuple[SttRoute, ...]:
    """The routes a clip is offered to, in order, by ``language`` (the app's locale): the
    language its user most likely speaks, which picks the transcriber that reads it best.
    The transcript is in whatever language the clip is spoken in (``_transcribe_with``)."""
    code = speech_gateway.stt_language_code(language)
    return tuple(
        route for route in STT_ROUTES if route.languages is None or code in route.languages
    )


def live_talk_routes(language: str | None) -> tuple[SttRoute, ...]:
    """A live talk utterance's routes (owner, 2026-12-18): Whisper first in its languages,
    0.4 to 1.1 s a sentence at about $0.0005 a minute of speech, then Gemini; Gemini first in
    every other, Amharic and Hindi included, which Whisper writes wrong; then the clip's own.
    The call listened through gpt-live-transcribe, $0.017 a minute of the call silent or not,
    which wrote Portuguese and Amharic wrong; a clip bills only what was said."""
    rest = [route for route in stt_routes_for(language) if route is not _GEMINI_ROUTE]
    if rest and rest[0] is _WHISPER_ROUTE:
        return (_WHISPER_ROUTE, _GEMINI_ROUTE, *rest[1:])
    return (_GEMINI_ROUTE, *rest)


def resolve_stt_model(settings: Settings, alias: str = _STT_ALIAS) -> str:
    """The model a route's alias sends. ``SPEECH_TRANSCRIPTION_MODEL`` overrides Whisper's
    with another of OpenRouter's Whisper models; any other value (``gpt-4o-mini-transcribe``
    from when the clip went to OpenAI directly) uses the catalog's model."""
    override = (settings.speech_transcription_model or "").strip()
    if alias == _STT_ALIAS and transcription_gateway.can_transcribe_with(override):
        return override
    return openrouter_slug(alias)


async def _transcribe_with(
    settings: Settings, route: SttRoute, audio_bytes: bytes, filename: str, language: str | None
) -> str | None:
    """One route's transcript of the clip, in the language spoken.

    ``language`` is the app's, never the clip's: a user may speak another one. It chose this
    route (``stt_routes_for``); Whisper is not told it, Gemini only Amharic (``GEMINI_TOLD``),
    OpenAI's transcribers only as a hint they do not translate to (each gateway's payload says
    what was measured)."""
    model = resolve_stt_model(settings, route.alias)
    # The catalog entry's key names the provider, and so the gateway that calls it.
    if model_catalog.get(route.alias).api_key_field == model_catalog.OPENROUTER_KEY:
        code = speech_gateway.stt_language_code(language)
        told = code if route is _GEMINI_ROUTE and code in GEMINI_TOLD else None
        return await transcription_gateway.transcribe_via_openrouter(
            settings,
            audio_bytes,
            filename=filename,
            model=model,
            heard_in=route.languages,
            language=told,
        )
    return await speech_gateway.transcribe_via_openai(
        settings, audio_bytes, filename=filename, model=model, language=language
    )


async def transcribe_audio(
    settings: Settings,
    audio_bytes: bytes,
    *,
    filename: str = "speech.m4a",
    language: str | None = None,
    on_call: Callable[[], None] | None = None,
    on_spend: Callable[[float], None] | None = None,
    routes: tuple[SttRoute, ...] | None = None,
) -> str | None:
    """The transcript, or None on a failure. ``on_call`` runs just before the provider
    is first asked (the mock counts as one): from then on the call may be billed.
    ``on_spend`` gets each asked transcriber's estimated cost (``STT_ROUTES``); ``routes``
    replaces the language's own (``live_talk_routes``)."""
    if not settings.speech_transcription_enabled:
        return None
    if not audio_bytes or len(audio_bytes) > SPEECH_MAX_AUDIO_BYTES:
        logger.warning(
            "Speech transcription rejected: payload size=%s",
            len(audio_bytes) if audio_bytes else 0,
        )
        return None
    if mock_llm.should_mock_llm(settings):
        if on_call is not None:
            on_call()
        return "This is a mock transcription."

    loop = asyncio.get_running_loop()
    deadline = loop.time() + STT_DEADLINE_SECONDS
    asked = False
    for route in routes if routes is not None else stt_routes_for(language):
        if not model_health.is_available(model_catalog.get(route.alias), settings):
            continue
        left = deadline - loop.time()
        if left <= 0:
            break
        if not asked and on_call is not None:
            on_call()
        asked = True
        if on_spend is not None:
            on_spend(clip_spend(route, compressed_size(audio_bytes)))
        budget = min(left, route.try_seconds) if route.try_seconds else left
        try:
            async with asyncio.timeout(budget):
                text = await _transcribe_with(settings, route, audio_bytes, filename, language)
        except TimeoutError:
            logger.warning(
                "Speech transcription timed out alias=%s after=%.1fs", route.alias, budget
            )
            text = None
        if text is not None:
            return sanitize_transcript(text, audio_size=compressed_size(audio_bytes))
        logger.warning("Speech transcription route failed alias=%s", route.alias)
    return None


def _keyed_aliases(settings: Settings, language: str | None) -> list[str]:
    """Listen's models for ``language`` whose provider key is set, first choice first."""
    return [
        alias
        for alias in model_catalog.read_aloud_aliases(language)
        if getattr(settings, model_catalog.get(alias).api_key_field, "")
    ]


class _PlayedOnce:
    """Says a clip played, once: at its first piece, so one cut off or failed after it is still
    billed, or when it is whole."""

    def __init__(self, clip: ListenClip, on_played: Callable[[ListenClip], None] | None) -> None:
        self._clip = clip
        self._on_played = on_played

    def say(self) -> None:
        on_played, self._on_played = self._on_played, None
        if on_played is not None:
            on_played(self._clip)

    def on_piece(
        self, hand_on: gemini_speech_gateway.OnPiece | None
    ) -> gemini_speech_gateway.OnPiece | None:
        if hand_on is None:
            return None

        async def piece(audio: bytes, content_type: str) -> None:
            self.say()
            await hand_on(audio, content_type)

        return piece


def voice_drifts(reading: ListenReading | None) -> bool:
    """Whether the reading's engine changes its voice from one request to the next: Gemini's
    one voice ran from 130 to 286 Hz over eight Amharic sentences asked for one by one, a
    man's pitch to a woman's, and from 164 to 175 asked for together (2026-12-29)."""
    return reading is not None and model_catalog.get(reading.alias).provider == "gemini"


def listen_plan(
    settings: Settings, text: str, language: str | None, reading: ListenReading | None
) -> tuple[str | None, list[str]]:
    """The language a clip is read in and the models to try, in order.

    A rest clip that names its reading (``ListenReading``) plays in that reading's model and
    language, whatever its own words read as: the lead decided the voice once, for the whole
    reply. Its models are that one, then the backups after it in the lane. A reading this
    server cannot honour (its model is gone, has no key, or does not read its language) and a
    clip with no reading (a lead, a reply in one clip) decide by the text (``lead_language``).
    """
    if reading is not None:
        aliases = _keyed_aliases(settings, reading.language)
        if reading.alias in aliases:
            return reading.language, aliases[aliases.index(reading.alias) :]
    spoken = lead_language(text, language)
    return spoken, _keyed_aliases(settings, spoken)


async def synthesize_speech(
    settings: Settings,
    text: str,
    *,
    language: str | None = None,
    reply_voice: str | None = None,
    reading: ListenReading | None = None,
    on_call: Callable[[], None] | None = None,
    on_played: Callable[[ListenClip], None] | None = None,
    on_piece: gemini_speech_gateway.OnPiece | None = None,
) -> tuple[bytes, str] | None:
    """Return (audio_bytes, content_type) of ``text`` played aloud.

    A lead clip's own language picks the engine (``text_language``, then the engine settings
    name for it, ``model_catalog.read_aloud_aliases``): Kokoro for en/es/fr/hi/pt, Gemini TTS
    for the rest and for a text whose language is unclear. ``reading`` is the voice the
    reading's earlier clips played in, and a rest clip keeps it (``listen_plan``). Each engine
    gets two tries, all within ``LISTEN_CLIP_DEADLINE_SECONDS``; when both fail, its backup
    reads the clip (Kokoro's is Gemini Flash-Lite, whose is Gemini Flash), and the
    ``ListenClip`` says so, so the rest of the reading stays on the backup. Live talk speaks
    its sentences through here too (``speech.live_turn``). ``language`` is
    the app's locale and ``reply_voice`` the reply voice the user picked (``voice_catalog``).
    ``on_call`` runs just before the first provider is asked (the mock counts as one), and
    ``on_played`` with what played the clip (``ListenClip``). ``on_piece`` gets the audio a
    Gemini voice has ready before the clip is whole; the rest of it is returned."""
    if not settings.speech_tts_enabled:
        return None
    # Kokoro reads an emoji by its name ("party popper"): no voice is given one.
    plain = " ".join(without_emoji(text or "").split()).strip()
    if not plain:
        return None
    if len(plain) > _MAX_TTS_CHARS:
        plain = plain[:_MAX_TTS_CHARS]
    spoken, aliases = listen_plan(settings, plain, language, reading)
    # Mock chat must not fake TTS when a key is present: a stub MP3 fails
    # playback and the app falls back to on-device speech.
    if mock_llm.should_mock_llm(settings) and not aliases:
        if on_call is not None:
            on_call()
        return _MOCK_MP3_BYTES, "audio/mpeg"
    if not aliases:
        return None
    if on_call is not None:
        on_call()
    deadline = time.monotonic() + LISTEN_CLIP_DEADLINE_SECONDS
    for alias in aliases:
        speaker = voice_for(alias, spoken, reply_voice)
        price = model_catalog.get(alias).usd_per_m_chars or 0.0
        played = _PlayedOnce(ListenClip(alias, spoken, len(plain) * price / 1_000_000), on_played)
        audio: tuple[bytes, str] | None = None
        for attempt in range(1, _TRIES_PER_MODEL + 1):
            left = deadline - time.monotonic()
            if left <= 0:
                logger.warning("Listen clip out of time model=%s try=%s", alias, attempt)
                return None
            try:
                audio = await asyncio.wait_for(
                    speak_with(settings, alias, plain, speaker, on_piece=played.on_piece(on_piece)),
                    timeout=left,
                )
            except TimeoutError:
                audio = None
            if audio is not None:
                break
            logger.warning("Listen clip failed model=%s try=%s", alias, attempt)
        if audio is None:
            continue
        logger.info(
            "Listen clip model=%s language=%s chars=%s", alias, log_safe(spoken), len(plain)
        )
        played.say()
        return audio
    return None


async def speak_with(
    settings: Settings,
    alias: str,
    text: str,
    voice: str,
    *,
    on_piece: gemini_speech_gateway.OnPiece | None = None,
) -> tuple[bytes, str] | None:
    """One voice engine's audio of ``text`` in ``voice``, by its catalog provider: the one
    seam every spoken clip goes through (Listen, live talk, the voice preview). None when it
    fails."""
    if model_catalog.get(alias).provider == "gemini":
        return await gemini_speech_gateway.synthesize_via_gemini(
            settings, text, model=openrouter_slug(alias), voice=voice, on_piece=on_piece
        )
    return await openrouter_speech_gateway.synthesize_via_openrouter(
        settings, text, model=openrouter_slug(alias), voice=voice
    )
