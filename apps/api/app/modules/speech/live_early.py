"""Live talk's words before the utterance is over.

The phone sends what the user has said at each short pause (an ``early`` frame: the sound since
the last one, raw 16-bit mono PCM), and it is transcribed at once, beside the wait that decides
whether they are done. The turn that follows names the utterance (``early``) in place of a clip,
and its words are usually written by then: the upload and the transcriber no longer start only
after that wait. A user who goes on talking sends more, and the whole is transcribed again.
A long run of speech comes in parts (``more``), transcribed only at its pause. Each pause's words
go to the phone as they are written, so the user sees what they said while they go on talking.
While the phone shows the chat it sends a part about every second (``show``), whose words are
written only to be seen: they lack the sound still coming, so no turn is answered by them.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import io
import logging
import wave
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.modules.speech.schemas import SPEECH_MAX_AUDIO_BYTES, SPEECH_MAX_B64_CHARS

logger = logging.getLogger(__name__)

_SAMPLE_WIDTH = 2
_LOWEST_RATE = 8_000
_HIGHEST_RATE = 48_000
# The pauses of one utterance transcribed at most; past them its turn asks for the whole.
_MOST_PAUSES = 30
# Transcriptions of the call's utterances under way at most: each holds the whole clip so far.
_MOST_UNDER_WAY = 3
# A part's words are asked for once the clip grew by this share since the last ask: each ask is
# the whole clip so far, so a long run of speech is asked about less and less often.
_SHOWN_GROWTH = 0.1
# How a transcriber ends a clip cut in mid-sentence: not the user's full stop.
_CUT_END = ".…。።।"

Words = tuple[str | None, float]
# An utterance's number in the call and its clip so far, to its words and their cost; it raises when
# the account may not ask now.
Transcribe = Callable[[int, bytes], Awaitable[Words]]
# What is shown of an utterance still being said: its id and its words so far.
Show = Callable[[str, str], Awaitable[object]]


def pcm_wav(pcm: bytes, sample_rate: int) -> bytes:
    """16-bit mono PCM as a WAV file."""
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(_SAMPLE_WIDTH)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return out.getvalue()


@dataclass(frozen=True)
class Said:
    """An utterance that ended: its whole clip, how long that runs, and its words being
    written (None: not asked for since its last sound)."""

    clip: bytes
    seconds: float
    words: asyncio.Task[Words | None] | None


class EarlySpeech:
    """The utterance being said: its sound so far, and its words being written."""

    def __init__(self, transcribe: Transcribe, show: Show) -> None:
        self._transcribe = transcribe
        self._show = show
        self._id = ""
        # Counted here, never the phone's word: an id left and used again is a new utterance.
        self._number = 0
        self._rate = 0
        self._pcm = bytearray()
        self._pauses = 0
        # How much sound the words shown had: words of less, written late, are not shown.
        self._shown = 0
        # The words of a part, being written to be seen, and how much sound they were asked of.
        self._preview: asyncio.Task[None] | None = None
        self._previewed = 0
        self._words: asyncio.Task[Words | None] | None = None
        # Every transcription asked for: one overtaken by more speech still ends and is billed.
        self._asked: set[asyncio.Task[Words | None]] = set()

    def take(self, frame: dict[str, Any]) -> bool:
        """An ``early`` frame: its sound joins the utterance's; False when it is not one."""
        early_id, raw, rate = frame.get("id"), frame.get("audio_base64"), frame.get("sample_rate")
        if not isinstance(early_id, str) or not 0 < len(early_id) <= 64:
            return False
        if not isinstance(raw, str) or len(raw) > SPEECH_MAX_B64_CHARS:
            return False
        if not isinstance(rate, int) or not _LOWEST_RATE <= rate <= _HIGHEST_RATE:
            return False
        try:
            pcm = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError):
            return False
        if early_id != self._id:
            self._id, self._rate, self._pcm = early_id, rate, bytearray()
            self._pauses = self._shown = self._previewed = 0
            self._number += 1
        if (
            not pcm
            or len(pcm) % _SAMPLE_WIDTH
            or rate != self._rate
            or len(self._pcm) + len(pcm) > SPEECH_MAX_AUDIO_BYTES - 1_024
        ):
            return False
        self._pcm += pcm
        if frame.get("more") is not True:
            self._pauses += 1
        if (
            frame.get("more") is True
            or self._pauses > _MOST_PAUSES
            or len(self._asked) >= _MOST_UNDER_WAY
        ):
            self._words = None  # those written so far lack this sound
            if frame.get("show") is True:
                self._preview_words()
            return True
        clip = pcm_wav(bytes(self._pcm), rate)
        task = asyncio.create_task(self._write(self._number, len(self._pcm), clip))
        self._words = task
        self._asked.add(task)
        task.add_done_callback(self._asked.discard)
        return True

    def _preview_words(self) -> None:
        """The words so far of speech still going, one ask at a time and none beside a pause's."""
        size = len(self._pcm)
        busy = self._asked or (self._preview is not None and not self._preview.done())
        if busy or size < self._previewed * (1 + _SHOWN_GROWTH):
            return
        self._previewed = size
        clip = pcm_wav(bytes(self._pcm), self._rate)
        self._preview = asyncio.create_task(self._write_preview(self._number, size, clip))

    async def _write_preview(self, number: int, size: int, clip: bytes) -> None:
        await self._write(number, size, clip, cut=True)

    async def _write(
        self, number: int, size: int, clip: bytes, *, cut: bool = False
    ) -> Words | None:
        try:
            words = await self._transcribe(number, clip)
        except Exception as exc:
            # Refused (minutes, spend, consent, rate) or failed: the turn asks again, and says
            # what went wrong.
            logger.warning("live talk: early words failed: %s", type(exc).__name__)
            return None
        # Over, or another begun: the turn's own transcript is what shows then.
        text = (words[0] or "").rstrip(_CUT_END) if cut else words[0]
        if text and self._id and number == self._number and size > self._shown:
            self._shown = size
            await self._show(self._id, text)
        return words

    def finish(self, early_id: str) -> Said | None:
        """The utterance ended; None when this is not the one being said."""
        if early_id != self._id or not self._pcm:
            return None
        seconds = len(self._pcm) / _SAMPLE_WIDTH / self._rate
        said = Said(pcm_wav(bytes(self._pcm), self._rate), seconds, self._words)
        self._id, self._pcm, self._words = "", bytearray(), None
        return said
