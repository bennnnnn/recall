"""Live talk's transcriber: one OpenAI transcription session for the whole call.

The owner (2026-12-17) chose to transcribe as the user speaks: the phone streams the call's mic
over WebRTC to a transcription-only session on the dictation model (gpt-live-transcribe, each
word written about 0.3 s after it is said), so when the user stops the words are already
written. The phone commits the turn and sends its text up the socket, and the chat turn starts
at once, with no whole clip to transcribe. gpt-live-transcribe takes no server VAD: the phone's
VAD ends each turn and commits it (``docs/LIVE_TALK.md``).

As with live dictation, the server mints the session's secret and keeps it, opens the call with
the phone's offer, so no OpenAI key or secret reaches the phone (Golden Rule 1), and hangs it
up: when the call's socket closes, or by the ``dictation_hangup`` job after an hour
whatever the phone does. The session takes none of the day's voice inputs; the call's minutes
are charged as before (the user's speech and the reply spoken). Its own seconds and cost are
logged per call (``live_talk_listen``) and counted toward the voice spend.
"""

from __future__ import annotations

import logging
import secrets
import time
from dataclasses import dataclass, field
from uuid import UUID

from redis.asyncio import Redis

from app.core.config import Settings
from app.gateways import openai_speech_gateway
from app.modules.speech import dictation
from app.services import quota as quota_service

logger = logging.getLogger(__name__)

# gpt-live-transcribe bills the audio streamed to it: about $0.017 a minute of call
# (dictation's own estimate, ``dictation._DICTATION_SPEND_USD``).
USD_PER_MINUTE = 0.017
# The hang-up job runs this long after OpenAI's session length: a phone that never hangs up
# stops costing then.
_HANGUP_GRACE_SECONDS = 30
_SESSION_MAX_SECONDS = 3600


@dataclass
class Listener:
    """The call's open transcriber: its session (``dictation``'s keys) and when it opened."""

    session_id: str
    opened_at: float = field(default_factory=time.monotonic)


def listen_available(settings: Settings) -> bool:
    """Live talk transcribes as the user speaks: on, with OpenAI's key to mint the session."""
    return settings.live_talk_live_transcription_enabled and bool(settings.openai_api_key.strip())


async def open_listener(
    redis: Redis,
    settings: Settings,
    user_id: UUID,
    *,
    offer_sdp: str,
    language: str | None,
) -> tuple[Listener, str] | None:
    """Open the call's transcriber with the phone's offer: the listener and OpenAI's answer,
    or None when it could not be opened (the phone sends each turn's sound instead)."""
    model = dictation.dictation_model(settings)
    secret = await openai_speech_gateway.create_transcription_client_secret(
        settings,
        model=model,
        language=language,
        safety_identifier=openai_speech_gateway.safety_identifier(user_id),
    )
    if secret is None:
        return None
    call = await openai_speech_gateway.create_realtime_call(
        settings, client_secret=secret.value, offer_sdp=offer_sdp
    )
    if call is None:
        return None
    listener = Listener(session_id=f"live-{secrets.token_urlsafe(16)}")
    # By wall time, not the minutes left: a call's pauses cost no minutes, so a session cut
    # at the minutes left would fall silent while the user still has some.
    limit = _SESSION_MAX_SECONDS + _HANGUP_GRACE_SECONDS
    try:
        await dictation.hold_call(
            redis, settings, user_id, listener.session_id, call.call_id, hang_up_after=limit
        )
    except Exception:
        # Without its hang-up job nothing would end a call the phone forgot.
        logger.exception("live_talk_listen hang-up could not be scheduled; ending the call")
        if await openai_speech_gateway.hangup_realtime_call(settings, call.call_id) == "failed":
            logger.error("live_talk_listen call=%s could not be hung up", call.call_id)
        return None
    if "v=0" not in call.answer_sdp:
        await close_listener(redis, settings, user_id, listener)
        return None
    return listener, call.answer_sdp


async def close_listener(
    redis: Redis, settings: Settings, user_id: UUID, listener: Listener
) -> None:
    """Hang the transcriber up (the job retries a hang-up OpenAI did not confirm), and log
    and count what it cost."""
    await dictation.end(redis, settings, user_id, listener.session_id, heard=True)
    # OpenAI hangs a session up at its own limit (the hang-up job at the latest): a socket
    # left open past it is not billed (review of #3111).
    seconds = min(
        max(0.0, time.monotonic() - listener.opened_at),
        _SESSION_MAX_SECONDS + _HANGUP_GRACE_SECONDS,
    )
    usd = seconds / 60 * USD_PER_MINUTE
    await quota_service.record_voice_spend(redis, usd)
    logger.info("live_talk_listen seconds=%.1f usd=%.5f", seconds, usd)
