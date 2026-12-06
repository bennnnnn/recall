"""Speech request and response models."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

# Decoded audio cap. Router and transcribe_audio must use this same value
# so a 6MB clip is 413, not a service None → 502 after quota reserve.
SPEECH_MAX_AUDIO_BYTES = 5_000_000
SPEECH_MAX_B64_CHARS = 4 * ((SPEECH_MAX_AUDIO_BYTES + 2) // 3)
SPEECH_MAX_REQUEST_BYTES = SPEECH_MAX_B64_CHARS + 4096


class SpeechTranscriptionOut(BaseModel):
    text: str


class SpeechTranscriptionIn(BaseModel):
    audio_base64: str = Field(max_length=SPEECH_MAX_B64_CHARS)
    filename: str = "speech.m4a"
    language: str | None = Field(default=None, max_length=16)
    # A live dictation's clip (what was said from the tap while its call connected, or the
    # whole take when the call never came up): transcribed under that take's voice input
    # while it still holds it (``dictation.claim_slot``), never a second one.
    dictation_call_id: str | None = Field(default=None, min_length=8, max_length=128)


class ListenReading(BaseModel):
    """The voice one reading (a reply played aloud, in clips) plays in, decided once by its
    lead clip: the catalog alias that played the clip and the language it was read in (None:
    unclear, the any-language model). Every response carries it; the phone sends it back on
    each rest clip, so the whole reading stays in one model and voice. A model that failed
    twice on a clip hands the reading to its backup, and the response names the backup."""

    alias: str = Field(min_length=1, max_length=64)
    language: str | None = Field(default=None, pattern=r"^[a-z]{2}$")


class SpeechTtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    language: str | None = Field(default=None, max_length=16)
    model: str | None = Field(default=None, max_length=64)
    # "lead" + one or more "rest" clips are one user tap: reserve quota on lead only.
    part: str | None = Field(default="full", max_length=8)
    # SHA-256 prefix of the lead clip text. Required for unbilled ``rest``.
    lead_hash: str | None = Field(default=None, max_length=64)
    # A rest clip: the reading's voice, as the clip before it answered (``ListenReading``).
    reading: ListenReading | None = None


class SpeechTtsOut(BaseModel):
    audio_base64: str
    content_type: str = "audio/mpeg"
    model: str = "speech-tts-model"
    lead_hash: str | None = None
    # The voice this clip played in: the phone sends it with the reading's next clip.
    reading: ListenReading | None = None


class SpeechLiveStatusOut(BaseModel):
    """Live talk for this user. ``remaining`` / ``limit`` are whole minutes of this
    billing month (a trial's, or the UTC month with no paid period); the ``*_seconds``
    fields are exact. ``resets_at``: when the next month's minutes start (None in a
    trial, whose minutes end with it)."""

    enabled: bool
    entitled: bool
    remaining: int
    limit: int
    remaining_seconds: int = 0
    limit_seconds: int = 0
    min_session_seconds: int = 0
    resets_at: datetime | None = None


class VoicePreviewIn(BaseModel):
    # A voice id: Kokoro's ("af_heart") or OpenAI's ("marin"), checked against its engine.
    voice: str = Field(min_length=1, max_length=16)
    # "reply": the TTS (Listen) voice; "live": the live talk voice.
    kind: Literal["reply", "live"]


class VoicePreviewOut(BaseModel):
    audio_base64: str
    content_type: str = "audio/mpeg"
