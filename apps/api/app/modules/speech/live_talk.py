"""Live talk's minutes for the phone: whether it may call, and how long is left."""

from __future__ import annotations

from redis.asyncio import Redis

from app.core.config import Settings
from app.models.orm import User
from app.modules.billing import can_use
from app.modules.speech.schemas import SpeechLiveStatusOut
from app.services import quota as quota_service


def live_talk_available(settings: Settings) -> bool:
    """Live talk's switch, and the two it runs on: the user's words are transcribed and the
    reply is read aloud. With read-aloud off a call ran, and was charged, in silence."""
    return (
        settings.speech_live_talk_enabled
        and settings.speech_transcription_enabled
        and settings.speech_tts_enabled
    )


async def live_talk_status(redis: Redis, user: User, settings: Settings) -> SpeechLiveStatusOut:
    enabled = live_talk_available(settings)
    cycle = quota_service.live_talk_cycle(user, settings)
    remaining_seconds = await quota_service.live_talk_seconds_left(redis, user.id, cycle)
    return SpeechLiveStatusOut(
        enabled=enabled,
        entitled=enabled and can_use(user, "live_talk", settings),
        remaining=remaining_seconds // 60,
        limit=cycle.allowance_seconds // 60,
        remaining_seconds=remaining_seconds,
        limit_seconds=cycle.allowance_seconds,
        min_session_seconds=max(1, settings.live_talk_min_session_seconds),
        resets_at=cycle.resets_at,
    )
