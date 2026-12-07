"""Direct OpenAI Realtime boundary for live talk and live dictation.

Listen's tts-1 clips and the recorded dictation fallback use speech_gateway (Kokoro's
Listen clips go through OpenRouter, ``openrouter_speech_gateway``). No OpenAI key reaches the phone: the server mints a short-lived Realtime client
secret (a live talk session, or a transcription-only one for the composer mic), keeps it,
and posts the phone's WebRTC offer with it (``create_realtime_call``), so it learns the
call's id and can end the call itself with the permanent key (``hangup_realtime_call``).
The audio still flows phone <-> OpenAI.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from typing import Literal

import httpx

from app.core.config import Settings
from app.core.log_text import log_safe
from app.gateways.http_client import get_pooled_client
from app.gateways.speech_gateway import mark_stt_language_refused, stt_language_hint
from app.models.model_catalog import openrouter_slug
from app.models.voice_catalog import DEFAULT_LIVE_VOICE

logger = logging.getLogger(__name__)

_OPENAI_REALTIME_CLIENT_SECRETS_URL = "https://api.openai.com/v1/realtime/client_secrets"
_OPENAI_REALTIME_CALLS_URL = "https://api.openai.com/v1/realtime/calls"
_REALTIME_TIMEOUT_SECONDS = 10.0
# A hang-up is one short request; /live/end waits for it, so it may not hang. A call whose
# phone already closed its peer answers 404 only after about 5.2 s (measured 2026-11-23):
# at 5 s every such hang-up timed out as "failed", so the call was never settled.
_HANGUP_TIMEOUT_SECONDS = 9.0
# OpenAI's call ids (``rtc_…``), read from the answer's Location header; anything else
# is refused before it becomes part of a URL.
_CALL_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_REALTIME_CONNECT_RETRIES = 2
_LIVE_TALK_ALIAS = "live-talk-model"
_REALTIME_INPUT_TRANSCRIBE_MODEL = "gpt-live-transcribe"
# OpenAI refused the session as a bad request: one that named a transcription language is
# minted again without it, so a code the transcriber does not take never fails live talk
# for everyone in that language.
_REFUSED_SESSION = frozenset({400, 422})
# Live dictation's transcription-only sessions. gpt-live-transcribe writes words as they
# are spoken (measured 2026-11-23: each word about 0.3 s after it is said); the gpt-4o
# transcribers write a whole segment only after a pause. An operator override outside
# these is not used.
_STREAMING_TRANSCRIBERS = frozenset({"gpt-live-transcribe"})
_REALTIME_TRANSCRIBE_MODELS = _STREAMING_TRANSCRIBERS | {
    "gpt-4o-transcribe",
    "gpt-4o-mini-transcribe",
}
# A dictation's secret only opens its one call, right after the mint.
_DICTATION_SECRET_SECONDS = 60
_DICTATION_PROMPT = (
    "Transcribe only the words the user says; never make up words for silence or background noise."
)


@dataclass(frozen=True, slots=True)
class RealtimeClientSecretResult:
    value: str
    expires_at: int


@dataclass(frozen=True, slots=True)
class RealtimeCallResult:
    """OpenAI's SDP answer for the phone, and the id of the call it opened."""

    answer_sdp: str
    call_id: str


# ``ended``: OpenAI confirmed the hang-up. ``gone``: it no longer knows the call (404,
# 410), which it opened for us, so the call is not live (the phone's own hang-up got
# there first). ``failed``: anything else, a 400 or 409 included, since neither says the
# call is over: no answer, our key or rate refused, a request it would not take, or its
# own error. The call may still be running, so nothing is refunded and the caller tries
# again.
HangupOutcome = Literal["ended", "gone", "failed"]
_NO_LIVE_CALL = frozenset({404, 410})


def safety_identifier(user_id: object) -> str:
    """The user as OpenAI's safety identifier: a hash, never the id itself."""
    return hashlib.sha256(f"recall:{user_id}".encode()).hexdigest()


def realtime_model(settings: Settings) -> str:
    """The operator's override, else the catalog's live-talk model (OpenAI's own name)."""
    override = settings.openai_realtime_model.strip()
    return override or openrouter_slug(_LIVE_TALK_ALIAS).removeprefix("openai/")


def _input_transcription(language: str | None) -> dict[str, str]:
    """How the user's own words are transcribed. With no language named, a short reply came
    back in another one ("Gut.", "Sí." for "Good", "Yes"): the app's language is the hint,
    as dictation's is."""
    transcription = {
        "model": _REALTIME_INPUT_TRANSCRIBE_MODEL,
        "prompt": (
            "Transcribe only words actually spoken by the user. "
            "Do not invent speech from silence, background noise, "
            "music, or assistant speaker playback."
        ),
    }
    code, named = stt_language_hint(language)
    if code:
        transcription["language"] = code
    elif named:
        transcription["prompt"] = f"{transcription['prompt']} {named}"
    return transcription


def realtime_session_config(
    settings: Settings,
    instructions: str,
    *,
    barge_in: bool = False,
    tools_enabled: bool = False,
    voice: str | None = None,
    language: str | None = None,
) -> dict[str, object]:
    config: dict[str, object] = {
        "type": "realtime",
        "model": realtime_model(settings),
        "output_modalities": ["audio"],
        "instructions": instructions,
        "audio": {
            "input": {
                # WebRTC manages playback truncation on interruption. Older
                # clients and the iOS Simulator retain half-duplex behavior.
                "noise_reduction": {"type": "near_field"},
                "turn_detection": {
                    "type": "server_vad",
                    "threshold": 0.5,
                    "prefix_padding_ms": 300,
                    "silence_duration_ms": 500,
                    "create_response": False,
                    "interrupt_response": barge_in,
                },
                "transcription": _input_transcription(language),
            },
            "output": {"voice": voice or DEFAULT_LIVE_VOICE},
        },
    }
    if tools_enabled:
        config["tools"] = [
            {
                "type": "function",
                "name": name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string", "maxLength": 500}},
                    "required": ["query"],
                    "additionalProperties": False,
                },
            }
            for name, description in (
                (
                    "memory_lookup",
                    "Look up relevant saved personal preferences or past context when needed. Never dump the user's profile.",
                ),
                (
                    "web_search",
                    "Check live facts such as news, scores and current prices. Not for greetings or ordinary personal advice. Never search private profile details.",
                ),
            )
        ]
    return config


async def create_realtime_client_secret(
    settings: Settings,
    *,
    instructions: str,
    safety_identifier: str,
    barge_in: bool = False,
    tools_enabled: bool = False,
    voice: str | None = None,
    language: str | None = None,
) -> RealtimeClientSecretResult | None:
    """Mint a short-lived key that mobile can use for direct WebRTC setup."""
    key = settings.openai_api_key.strip()
    if not key or not settings.speech_realtime_voice_enabled:
        return None

    model = realtime_model(settings)
    client = get_pooled_client(
        _REALTIME_TIMEOUT_SECONDS,
        connect_retries=_REALTIME_CONNECT_RETRIES,
    )
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "OpenAI-Safety-Identifier": safety_identifier[:128],
    }

    def session(spoken: str | None) -> dict[str, object]:
        return realtime_session_config(
            settings,
            instructions,
            barge_in=barge_in,
            tools_enabled=tools_enabled,
            voice=voice,
            language=spoken,
        )

    try:
        first = session(language)
        response = await _post_client_secret(client, headers, first)
        sent = _sent_language(first)
        if response.status_code in _REFUSED_SESSION and sent:
            # The code is never logged: it came from the account's locale.
            logger.warning(
                "OpenAI Realtime refused the session's transcription language status=%s; "
                "minting it without the language",
                response.status_code,
            )
            if "language" in response.text:
                # Every voice path names this language from now on (``speech_gateway``).
                mark_stt_language_refused(sent)
                retry = session(language)
            else:
                retry = session(None)
            response = await _post_client_secret(client, headers, retry)
        if response.status_code >= 400:
            logger.warning(
                "OpenAI Realtime client-secret failed model=%s status=%s body=%s",
                log_safe(model),
                response.status_code,
                response.text[:800],
            )
        response.raise_for_status()
        payload = response.json()
        value = str(payload.get("value") or "").strip()
        expires_at = int(payload.get("expires_at") or 0)
        if not value:
            logger.warning("OpenAI Realtime client-secret response missing value")
            return None
        return RealtimeClientSecretResult(value=value, expires_at=expires_at)
    except Exception:
        logger.exception("Could not mint OpenAI Realtime client secret")
        return None


async def _post_client_secret(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    session: dict[str, object],
    *,
    expires_seconds: int | None = None,
) -> httpx.Response:
    body: dict[str, object] = {"session": session}
    if expires_seconds is not None:
        body["expires_after"] = {"anchor": "created_at", "seconds": expires_seconds}
    return await client.post(_OPENAI_REALTIME_CLIENT_SECRETS_URL, headers=headers, json=body)


def can_stream_transcribe_with(model: str) -> bool:
    """Whether ``model`` (``openai/`` or bare) can run a live dictation session."""
    return model.removeprefix("openai/") in _REALTIME_TRANSCRIBE_MODELS


def transcription_session_config(model: str, language: str | None) -> dict[str, object]:
    """A transcription-only Realtime session: the user's words come back as text, and no
    model ever answers. The app's language is the hint; a code OpenAI refused for it is
    named in the prompt instead. Neither forces it: gpt-live-transcribe wrote Spanish and
    Russian told ``["en"]``, English told ``["ru"]`` or ``["hi"]``, and English with Amharic
    named in the prompt, each as spoken (2026-12-01), unlike Whisper, which translates to
    the code it is told (``transcription_gateway``)."""
    bare = model.removeprefix("openai/")
    streams = bare in _STREAMING_TRANSCRIBERS
    code, named = stt_language_hint(language)
    transcription: dict[str, object] = {
        "model": bare,
        "prompt": f"{_DICTATION_PROMPT} {named}".strip(),
    }
    if code and streams:
        transcription["languages"] = [code]
    elif code:
        transcription["language"] = code
    # The streaming transcriber takes no server VAD: it writes words as they are spoken,
    # and the phone commits the rest once, on stop. The others write a segment only when
    # server VAD closes it at a pause.
    turn_detection: dict[str, object] | None = (
        None
        if streams
        else {
            "type": "server_vad",
            "threshold": 0.5,
            "prefix_padding_ms": 300,
            "silence_duration_ms": 400,
        }
    )
    return {
        "type": "transcription",
        "audio": {
            "input": {
                "noise_reduction": {"type": "near_field"},
                "transcription": transcription,
                "turn_detection": turn_detection,
            }
        },
    }


def _sent_language(session: dict[str, object]) -> str | None:
    """The language code a transcription session names, or None."""
    audio = session.get("audio")
    audio_input = audio.get("input") if isinstance(audio, dict) else None
    transcription = audio_input.get("transcription") if isinstance(audio_input, dict) else None
    if not isinstance(transcription, dict):
        return None
    code = transcription.get("language")
    languages = transcription.get("languages")
    if isinstance(languages, list) and languages:
        code = languages[0]
    return code if isinstance(code, str) and code else None


async def create_transcription_client_secret(
    settings: Settings, *, model: str, language: str | None, safety_identifier: str
) -> RealtimeClientSecretResult | None:
    """Mint a short-lived secret for one live dictation; the server keeps it.

    A language code OpenAI refuses (it takes no ``am``) is remembered, and the session is
    minted again without it, so dictation in that language works rather than failing."""
    key = settings.openai_api_key.strip()
    if not key:
        return None
    client = get_pooled_client(_REALTIME_TIMEOUT_SECONDS, connect_retries=_REALTIME_CONNECT_RETRIES)
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "OpenAI-Safety-Identifier": safety_identifier[:128],
    }
    try:
        session = transcription_session_config(model, language)
        response = await _post_client_secret(
            client, headers, session, expires_seconds=_DICTATION_SECRET_SECONDS
        )
        # Decided from what this request sent: a concurrent mint that marked the code refused
        # meanwhile must not stop this one from retrying without it.
        sent = _sent_language(session)
        refused = "language" in response.text
        if response.status_code in _REFUSED_SESSION and sent and refused:
            # The code is never logged: it came from the phone.
            logger.warning(
                "OpenAI refused the dictation session's language status=%s; "
                "minting it without the language",
                response.status_code,
            )
            mark_stt_language_refused(sent)
            response = await _post_client_secret(
                client,
                headers,
                transcription_session_config(model, language),
                expires_seconds=_DICTATION_SECRET_SECONDS,
            )
        if response.status_code >= 400:
            logger.warning(
                "OpenAI dictation client-secret failed model=%s status=%s body=%s",
                log_safe(model),
                response.status_code,
                response.text[:800],
            )
        response.raise_for_status()
        payload = response.json()
        value = str(payload.get("value") or "").strip()
        if not value:
            logger.warning("OpenAI dictation client-secret response missing value")
            return None
        return RealtimeClientSecretResult(
            value=value, expires_at=int(payload.get("expires_at") or 0)
        )
    except Exception:
        logger.exception("Could not mint an OpenAI dictation client secret")
        return None


def _call_id_from_location(location: str) -> str | None:
    """``/v1/realtime/calls/rtc_…`` (or the full URL) -> ``rtc_…``; None if it is not one."""
    candidate = location.strip().rstrip("/").rsplit("/", 1)[-1]
    return candidate if _CALL_ID.fullmatch(candidate) else None


async def create_realtime_call(
    settings: Settings, *, client_secret: str, offer_sdp: str
) -> RealtimeCallResult | None:
    """Post the phone's WebRTC offer with the session's client secret.

    None when OpenAI opened no call we can name: an error status, no Location header,
    or a request that failed. A result may carry an unusable answer; the caller checks
    it and hangs the call up.
    """
    client = get_pooled_client(
        _REALTIME_TIMEOUT_SECONDS,
        connect_retries=_REALTIME_CONNECT_RETRIES,
    )
    try:
        response = await client.post(
            _OPENAI_REALTIME_CALLS_URL,
            headers={
                "Authorization": f"Bearer {client_secret}",
                "Content-Type": "application/sdp",
            },
            content=offer_sdp.encode(),
        )
        if response.status_code >= 400:
            logger.warning(
                "OpenAI Realtime call failed status=%s body=%s",
                response.status_code,
                response.text[:400],
            )
            return None
        call_id = _call_id_from_location(response.headers.get("location", ""))
        if call_id is None:
            logger.warning("OpenAI Realtime call answered without a usable call id")
            return None
        return RealtimeCallResult(answer_sdp=response.text, call_id=call_id)
    except Exception:
        logger.exception("Could not open OpenAI Realtime call")
        return None


async def hangup_realtime_call(settings: Settings, call_id: str) -> HangupOutcome:
    """End a Realtime call (WebRTC or SIP) with the permanent key."""
    key = settings.openai_api_key.strip()
    if not key or not _CALL_ID.fullmatch(call_id):
        return "failed"
    try:
        response = await get_pooled_client(_HANGUP_TIMEOUT_SECONDS).post(
            f"{_OPENAI_REALTIME_CALLS_URL}/{call_id}/hangup",
            headers={"Authorization": f"Bearer {key}"},
        )
    except Exception:
        logger.warning("OpenAI Realtime hang-up failed call=%s", call_id, exc_info=True)
        return "failed"
    if response.status_code < 300:
        return "ended"
    if response.status_code in _NO_LIVE_CALL:
        return "gone"
    logger.warning(
        "OpenAI Realtime hang-up refused call=%s status=%s body=%s",
        call_id,
        response.status_code,
        response.text[:400],
    )
    return "failed"
