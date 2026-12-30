"""One live talk turn: what the user said, answered aloud while the reply is written.

1. **Listen.** The phone ends the turn at a short silence. Where the call's transcriber is open
   (``live_listen``: the words written as they are spoken) it sends the turn's text; else
   it sends what was said at each short pause (``live_early``), or, where its microphone cannot
   be streamed, the turn's clip. The server transcribes both with the recorded
   clip's transcribers and their language routing (``service.live_talk_routes``),
   Amharic's once the user is known to speak it (``LiveCall.note``).
2. **Think.** The words run as the chat's own turn (``chat.run_spoken_turn``): the same model,
   memory, checked answers and save as a typed message, with a voice note in the user's line.
3. **Speak.** The reply is cut into sentences as it streams (``sentences``), each said as words
   (``spoken_reply``) and sent to text-to-speech at once, several side by side, the clips
   going back in order (``speech_queue``), so the first audio follows the first sentence. A
   Gemini voice (Amharic, Russian, Turkish) waits for the whole reply, up to
   ``_ONE_VOICE_CHARS``, and says it in one voice.
4. **Interrupt.** ``stop`` (the user tapped, or spoke over the reply) stops the voice at once
   and the reply as a typed Stop does; what was written is saved.

The turn's minutes are its audio: the user's speech and the reply spoken
(``quota.charge_live_talk_seconds``), charged whether the turn ends or fails, and never past the
month's allowance: a reply that would run past it stops there, as a typed Stop does. Its
timing is one log line, ``live_talk_turn``: how its words came (``stt``: ``live``,
``early`` or ``clip``), end of speech to transcript, transcript to first token, first sentence
to first audio sent, and end of speech to first audio sent; the phone's own end of speech to first
audio heard follows as ``live_talk_heard``.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy.exc import SQLAlchemyError

from app.core.blocking import run_blocking
from app.core.config import Settings
from app.core.db import SessionLocal
from app.gateways.mp3_stream import mp3_seconds
from app.models.orm import Message, User
from app.models.schemas import MessageOut
from app.modules.chat import SpokenTurn, run_spoken_turn
from app.modules.conversation import history as chat_history
from app.modules.speech import service as speech_service
from app.modules.speech.english_said import english_said
from app.modules.speech.schemas import ListenReading
from app.modules.speech.sentences import SentenceSplitter
from app.modules.speech.speech_queue import Clip, OnPiece, SpeechQueue
from app.modules.speech.spoken_gate import SpokenGate
from app.modules.speech.spoken_reply import spoken
from app.modules.speech.voice_levels import voice_levels
from app.services import quota as quota_service
from app.services.text.text_language import lead_language, text_language

logger = logging.getLogger(__name__)

Send = Callable[[dict[str, Any]], Awaitable[bool]]

# A recorded clip is AAC (raw sound sent early knows its length, ``clip_seconds``); a second of
# it is never under 2 KB (16 kbit/s) or over 32 KB (256 kbit/s): the speech charged is the
# phone's length held between those.
_MIN_BYTES_PER_SECOND = 2_000
_MAX_BYTES_PER_SECOND = 32_000
# The quiet after which the phone sends what was said (``liveStreamEar``'s ``PAUSE_MS``, and one
# reading of 50 ms).
_PAUSE_SECONDS = 0.3
_WAV_HEADER = 44
_PCM_BYTES_PER_SECOND = 48_000
# A turn sent as text (the call's transcriber wrote it): its speech is the phone's length,
# held to at least what the words take to say (no one says more than 25 characters a second)
# and at most the time since the turn before it, and never over a turn's longest.
_MAX_CHARS_PER_SECOND = 25
_MAX_TURN_SECONDS = 120.0
# The phone starts a clip within this of receiving it, or gives up on it (``livePlayback``).
_MAX_START_SECONDS = 4.0
# A voice that drifts from one request to the next (``speech_service.voice_drifts``) is asked
# for this much of the reply at once: nearly every spoken reply whole.
_ONE_VOICE_CHARS = 400


# How long a clip's words, once written, wait to hear whether it was English.
_ENGLISH_WAIT_SECONDS = 1.0


@dataclass
class TurnAsk:
    """One spoken turn as the phone sent it."""

    turn_id: str
    audio: bytes
    filename: str
    speech_ms: int
    ended_ms_ago: int
    received_at: float = field(default_factory=time.monotonic)
    # How long the clip ran before the speech began: the listen's quiet, no speech to charge.
    lead_ms: int = 0
    # The words, when the call's transcriber wrote them (no clip then).
    text: str | None = None
    # The clip's words, already being written when the turn came (``live_early``).
    early_words: asyncio.Task[tuple[str | None, float] | None] | None = None
    # How long a clip streamed as raw sound runs: known exactly, not guessed from its size.
    clip_seconds: float | None = None
    # A text turn's longest speech: the seconds since the call's turn before it.
    max_speech_seconds: float = _MAX_TURN_SECONDS

    @property
    def speech_ended_at(self) -> float:
        return self.received_at - max(0, self.ended_ms_ago) / 1000

    @property
    def path(self) -> str:
        """How the words came: ``live`` (the call's transcriber), ``early`` (transcribed here
        from the user's pause) or ``clip`` (transcribed here once the turn came)."""
        if self.text is not None:
            return "live"
        return "clip" if self.early_words is None else "early"

    def speech_seconds(self, words: str | None = None) -> float:
        """The user's speech to charge: the phone's length, held to what the clip can hold,
        or, for a text turn, to what its words take to say and the time it had. ``words`` is
        a clip's transcript: its speech is never less than they take to say either."""
        reported = max(0, self.speech_ms) / 1000
        if self.text is not None:
            longest = min(max(0.0, self.max_speech_seconds), _MAX_TURN_SECONDS)
            return min(max(reported, len(self.text) / _MAX_CHARS_PER_SECOND), longest)
        size = len(self.audio)
        # The size's floor is every byte as speech at the highest rate; the quiet before the
        # speech is none (20 s of listening and 1 s said was charged 10 s, voice review 2026-12-21).
        # The lead is the phone's word, as its length is: what the transcript says holds both,
        # so a lead claimed over speech never makes the speech free (review of #3198).
        longest, most = size / _MIN_BYTES_PER_SECOND, size / _MAX_BYTES_PER_SECOND
        if self.clip_seconds is not None:
            # Raw sound: its own length, less the pause it was sent at.
            longest, most = self.clip_seconds, self.clip_seconds - _PAUSE_SECONDS
        floor = max(0.0, most - max(0, self.lead_ms) / 1000)
        said = len((words or "").strip()) / _MAX_CHARS_PER_SECOND
        return min(max(reported, floor, said), longest)


@dataclass
class LiveCall:
    """What a call's turns share: who is talking, in which chat, and how to answer."""

    redis: Redis
    settings: Settings
    user_id: UUID
    chat_id: UUID
    client_timezone: str | None
    language: str | None
    model: str | None
    send: Send
    # The user speaks Amharic in this chat, whatever the app's language: Whisper wrote it as
    # English ("But I'm going to sit down", 2026-12-29), so Gemini listens first, told so.
    amharic: bool = False

    def note(self, role: str, text: str) -> None:
        """A line of the chat: one the user said with Amharic in it, or a reply in Amharic
        (to a greeting heard as "Selam"), and the rest of the call is listened to in it."""
        said = role == "user" and _ethiopic(text)
        self.amharic = self.amharic or said or text_language(text) == "am"

    @property
    def spoken_language(self) -> str | None:
        """The language the call's transcribers are chosen by."""
        return "am" if self.amharic else self.language


def clip_seconds(audio: bytes, content_type: str) -> float:
    """How long a clip plays: a WAV's PCM (16-bit, 24 kHz mono, Gemini's) or an MP3's frames."""
    if content_type == "audio/wav":
        return max(0, len(audio) - _WAV_HEADER) / _PCM_BYTES_PER_SECOND
    return mp3_seconds(audio) or 0.0


class SpokenReply:
    """The reply's voice: pieces in, clips out in order, each in one voice and language."""

    def __init__(
        self,
        call: LiveCall,
        user: User,
        ask: TurnAsk,
        *,
        budget_seconds: float = float("inf"),
        on_over: Callable[[], None] = lambda: None,
        heard: str = "",
    ) -> None:
        self._call = call
        self._user = user
        self._ask = ask
        # The reply audio the month's minutes still hold: a clip past it is not sent, and
        # ``on_over`` stops the reply (the minutes ran out mid-reply).
        self._budget = budget_seconds
        self._on_over = on_over
        self.over = False
        # A lead too short to tell ("Sure!") is read in the language the user spoke, when
        # their words tell it, else the app's.
        self._expected = text_language(heard) or call.language
        self._words = heard
        self._gate = SpokenGate(self._user_lines)
        self._splitter = SentenceSplitter()
        # A text the turn took back: its clips not yet sent, and where its voice stood. It is
        # the reply again when no other came (``StreamAccum.restore_retracted``).
        self._taken_back: tuple[list[str], SpokenGate, SentenceSplitter] | None = None
        self._written = False
        self._language: str | None = None
        self._reading: ListenReading | None = None
        self.queue = SpeechQueue(
            self._synthesize,
            self._send_clip,
            parallel=call.settings.live_talk_tts_parallel,
            streamed=self._synthesize,
        )
        # The reply's pieces waiting to be said together, in one voice.
        self._together: list[str] = []
        self.seconds = 0.0
        self.usd = 0.0
        # When the user cut the reply off (``cut``); None while it plays on.
        self._cut_at: float | None = None
        # When the phone says the reply's first clip began to play (``heard``).
        self._heard_at: float | None = None
        # The reply voice the turn charged, and how to give back what a later cut never played.
        self._charged = 0.0
        self._refund: Callable[[float], Awaitable[None]] | None = None

    async def charged(self, seconds: float, refund: Callable[[float], Awaitable[None]]) -> None:
        """The turn charged ``seconds`` of this reply's voice. Every clip is usually sent, and
        charged, long before the phone has played it: a cut after this gives back the rest,
        and a cut made while the charge was being written gives it back now (review of #3111)."""
        self._charged = seconds
        self._refund = refund
        if self._cut_at is not None:
            self._refund = None
            if seconds > self.spoken_seconds:
                await refund(seconds - self.spoken_seconds)

    def heard(self, first_audio_ms: int) -> None:
        """The phone began playing the reply ``first_audio_ms`` after the user stopped
        speaking: its voice is counted from then, not from when the first clip was sent.
        Both clocks here run late, never early: the turn's end is placed when its frame
        arrived (a recorded clip's upload after it), and this frame arrives a transit after
        the play began. The earlier of the two is the nearer (review of #3194)."""
        from_speech = self._ask.speech_ended_at + max(0, first_audio_ms) / 1000
        self._heard_at = min(from_speech, time.monotonic())

    async def cut(self) -> None:
        """The user interrupted (a tap, a hang-up, a new turn): no more clips, the voice the
        phone held stops here, and voice already charged that never played is given back,
        a reply the minutes stopped (``over``) included."""
        if self._cut_at is None:
            self._cut_at = time.monotonic()
        await self.queue.cancel()
        refund, self._refund = self._refund, None
        if refund is not None and self._charged > self.spoken_seconds:
            await refund(self._charged - self.spoken_seconds)

    @property
    def spoken_seconds(self) -> float:
        """The reply audio to charge: every clip sent, or, once the user cut it off, no more than
        has played since it began. The server sends clips far ahead of the phone, which plays
        them in real time: on the S23 an interrupted story had sent 83 s of audio when 4 s had
        played. It began when the phone says it did (``heard``), held between the first clip's
        sending and ``_MAX_START_SECONDS`` after it; without word from the phone, at the send."""
        first = self.queue.first_sent_at
        if self._cut_at is None:
            return self.seconds
        if first is None:
            return 0.0
        began = first
        if self._heard_at is not None:
            began = min(max(first, self._heard_at), first + _MAX_START_SECONDS)
        return min(self.seconds, max(0.0, self._cut_at - began))

    @property
    def turn_id(self) -> str:
        return self._ask.turn_id

    @property
    def cut_short(self) -> bool:
        """A clip could not be made: the voice stopped before the reply's end."""
        return self.queue.cut_short

    def _add(self, piece: str) -> None:
        if self._reading is None:
            # The first piece decides the reply's language and engine, as Listen's lead clip
            # does: every clip after it plays in that one voice.
            self._language = lead_language(piece, self._expected)
            said = spoken(piece, self._language)
            language, aliases = speech_service.listen_plan(
                self._call.settings, said, self._expected, None
            )
            self._language = language
            if aliases:
                self._reading = ListenReading(alias=aliases[0], language=language)
        said = spoken(piece, self._language)
        # A rule line or a lone "…" says nothing: an engine may give no audio for it, which
        # would read as a failed clip and stop the voice (review of #3194).
        if any(char.isalnum() for char in said):
            self._queue(said)

    def _queue(self, said: str) -> None:
        if not speech_service.voice_drifts(self._reading):
            self.queue.add(said)
            return
        self._together.append(said)
        if sum(map(len, self._together)) >= _ONE_VOICE_CHARS:
            self._say_together()

    def _say_together(self) -> None:
        if self._together:
            self.queue.add(" ".join(self._together), streamed=True)
            self._together = []

    async def _user_lines(self) -> list[str]:
        """What the user said, this turn first, then their lines just before it."""
        try:
            async with SessionLocal() as session:
                rows = await chat_history.recent_messages(session, self._call.chat_id, limit=8)
        except SQLAlchemyError:
            logger.warning("live talk: the chat's lines unread", exc_info=True)
            return [self._words]
        return [self._words, *(row.content for row in rows if row.role == "user")]

    async def feed(self, token: str) -> None:
        self._written = self._written or bool(token.strip())
        self._say(self._splitter.feed(await self._gate.feed(token)))

    def _say(self, pieces: list[str]) -> None:
        for piece in pieces:
            self._add(piece)

    def retract(self) -> None:
        """The model's text so far is taken back and another answer follows: what was not said
        yet stays unsaid."""
        unsent = [*self.queue.drop_unsent(), *self._together]
        self._together = []
        if self._written:
            self._taken_back = (unsent, self._gate, self._splitter)
        self._gate, self._splitter = SpokenGate(self._user_lines), SentenceSplitter()
        self._written = False

    async def next_answer(self) -> None:
        """What follows is an answer of its own, judged from its own first words: what was
        written before a search is said out, and is no part of it."""
        if not self._written:
            return
        await self._say_the_rest(replaced=True)
        self._gate, self._splitter = SpokenGate(self._user_lines), SentenceSplitter()
        self._taken_back, self._written = None, False

    async def flush(self) -> None:
        """The reply ended: what is left of it is said."""
        if not self._written and self._taken_back is not None:
            unsent, self._gate, self._splitter = self._taken_back
            for text in unsent:
                self._queue(text)
        await self._say_the_rest()

    async def _say_the_rest(self, *, replaced: bool = False) -> None:
        self._say(self._splitter.feed(await self._gate.rest(replaced=replaced)))
        self._say(self._splitter.flush())
        self._say_together()

    async def _synthesize(
        self, text: str, on_piece: OnPiece | None = None
    ) -> tuple[bytes, str] | None:
        played: list[speech_service.ListenClip] = []
        try:
            audio = await speech_service.synthesize_speech(
                self._call.settings,
                text,
                language=self._call.language,
                reply_voice=self._user.reply_voice,
                reading=self._reading,
                on_played=played.append,
                on_piece=on_piece,
            )
        finally:
            # A voice cut off or lost partway was made, and is billed, too.
            for clip in played:
                self.usd += clip.usd
                await quota_service.record_voice_spend(self._call.redis, clip.usd)
        if played and audio is not None:
            # A clip its engine failed played on a backup: the rest of the reply keeps that
            # voice, as Listen's reading does, never trying the failed engine first again.
            self._reading = played[-1].reading
        return audio

    async def _send_clip(self, clip: Clip) -> None:
        length = clip_seconds(clip.audio, clip.content_type)
        if self.over or self.seconds + length > self._budget:
            if not self.over:
                self.over = True
                self._on_over()
            return
        self.seconds += length
        levels = await run_blocking("audio", voice_levels, clip.audio)
        await self._call.send(
            {
                "type": "audio",
                "turn_id": self._ask.turn_id,
                "seq": clip.seq,
                "audio_base64": base64.b64encode(clip.audio).decode("ascii"),
                "content_type": clip.content_type,
                "levels": levels,
                "text": clip.text,
            }
        )


def _ethiopic(text: str) -> bool:
    return any("\u1200" <= char <= "\u139f" for char in text)


async def _listened_to(
    call: LiveCall, ask: TurnAsk, on_spend: Callable[[float], None]
) -> str | None:
    """The clip's words. In a call with Amharic in it a clip written in Ethiopic may be English
    (``english_said``), read at the same time: it holds the words up by a second at most."""
    language = call.spoken_language
    english = (
        asyncio.create_task(
            english_said(call.settings, ask.audio, filename=ask.filename, on_spend=on_spend)
        )
        if language == "am"
        else None
    )
    try:
        text = await speech_service.transcribe_audio(
            call.settings,
            ask.audio,
            filename=ask.filename,
            language=language,
            on_spend=on_spend,
            routes=speech_service.live_talk_routes(language),
        )
        if english is None or (text and not _ethiopic(text)):
            return text
        try:
            async with asyncio.timeout(_ENGLISH_WAIT_SECONDS):
                return await english or text
        except TimeoutError:
            return text
    finally:
        if english is not None:
            english.cancel()


async def transcribe(call: LiveCall, ask: TurnAsk) -> tuple[str | None, float]:
    """The user's words (None when every transcriber failed) and their estimated cost here:
    a text turn's words are already written (the call's transcriber is billed per call)."""
    if ask.text is not None:
        return ask.text, 0.0
    if ask.early_words is not None:
        early = await ask.early_words
        if early is not None and early[0] is not None:
            return early
    spent: list[float] = []
    text = await _listened_to(call, ask, spent.append)
    if spent:
        await quota_service.record_voice_spend(call.redis, sum(spent))
    call.note("user", text or "")
    return text, sum(spent)


async def saved_rows(
    chat_id: UUID, message_id: str | None, *, words: str, user_saved: bool
) -> dict[str, Any]:
    """The turn's saved user and assistant rows, as the thread shows them. With no reply
    saved, the user's row only when this turn saved it and the chat's last user line is these
    words: never another turn's line (a barge-in's, a typed one)."""
    async with SessionLocal() as session:
        assistant: Message | None = None
        user: Message | None = None
        if message_id:
            assistant = await chat_history.message_in_chat(session, UUID(message_id), chat_id)
        if assistant is not None:
            before = await chat_history.messages_before(session, chat_id, assistant, limit=1)
            user = before[-1] if before and before[-1].role == "user" else None
        elif user_saved:
            last = await chat_history.last_user_message(session, chat_id)
            user = last if last is not None and last.content.strip() == words.strip() else None
    return {
        "user_message": MessageOut.model_validate(user).model_dump(mode="json") if user else None,
        "assistant_message": (
            MessageOut.model_validate(assistant).model_dump(mode="json") if assistant else None
        ),
    }


async def answer(
    call: LiveCall, ask: TurnAsk, words: str, reply: SpokenReply, stop: asyncio.Event
) -> SpokenTurn:
    """Run the chat turn on ``words`` and speak it: the saved reply's id, whether the user's
    line saved, and when the first token came. Raises what the turn raised before its reply
    streamed."""
    turn = await run_spoken_turn(
        call.redis,
        call.settings,
        user_id=call.user_id,
        chat_id=call.chat_id,
        content=words,
        model_alias=call.model,
        client_timezone=call.client_timezone,
        on_token=reply.feed,
        on_retract=reply.retract,
        on_next_answer=reply.next_answer,
        stop=stop,
    )
    if stop.is_set():
        await reply.queue.cancel()
    else:
        await reply.flush()
        await reply.queue.finish()
    return turn


def log_timing(
    ask: TurnAsk,
    *,
    transcribed_at: float,
    first_token_at: float | None,
    reply: SpokenReply,
    speech_s: float,
    stt_usd: float,
    interrupted: bool,
) -> None:
    """One turn's timings and costs; ``speech_s`` is the user's speech as it was charged."""

    def ms(start: float | None, end: float | None) -> str:
        return "-" if start is None or end is None else str(round((end - start) * 1000))

    queue = reply.queue
    reply_audio_s, tts_usd = reply.spoken_seconds, reply.usd
    logger.info(
        "live_talk_turn turn=%s stt=%s speech_to_transcript_ms=%s transcript_to_first_token_ms=%s "
        "first_token_to_first_sentence_ms=%s first_sentence_to_first_audio_ms=%s "
        "speech_to_first_audio_sent_ms=%s clips=%s "
        "speech_s=%.1f reply_audio_s=%.1f stt_usd=%.5f tts_usd=%.5f interrupted=%s",
        ask.turn_id,
        ask.path,
        ms(ask.speech_ended_at, transcribed_at),
        ms(transcribed_at, first_token_at),
        ms(first_token_at, queue.first_added_at),
        ms(queue.first_added_at, queue.first_sent_at),
        ms(ask.speech_ended_at, queue.first_sent_at),
        queue.sent,
        speech_s,
        reply_audio_s,
        stt_usd,
        tts_usd,
        interrupted,
    )
