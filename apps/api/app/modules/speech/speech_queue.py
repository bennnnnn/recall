"""A reply's spoken pieces made side by side and sent in order (live talk).

Each piece goes to text-to-speech as soon as the reply has written it (``add``), up to
``parallel`` at once, so a long sentence's clip never holds up the next one being made. The
clips are sent in the order the pieces were written, each as soon as it and every clip
before it are ready: a clip that finishes early waits for the ones before it. A clip the
engines could not make is made once more when that failure came quickly (a dropped
connection); one that took its time (the engines already tried every backup within their
deadline) is not, so a hung provider never doubles the silence. Failing, the voice stops there
(``cut_short``) rather than skip a sentence and say the ones after it: a worked answer heard
without its middle step misleads. ``cancel`` (the user interrupted) stops every clip still
being made, and nothing more is sent. A clip's audio is let go once it is sent.

A piece said as it is made (``add(streamed=True)``: a whole reply in one voice) goes out as
several clips, each sent once ready and every clip before it is; failing after some went out it
is not made again, which would say them twice.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# A clip that failed sooner than this is made once more; a later failure already used the
# engines' own tries and backups (``service.LISTEN_CLIP_DEADLINE_SECONDS``).
RETRY_FAILED_WITHIN_SECONDS = 10.0


@dataclass(frozen=True)
class Clip:
    """One spoken piece: its place in the reply's clips, its text and its audio."""

    seq: int
    text: str
    audio: bytes
    content_type: str


Audio = tuple[bytes, str]
OnPiece = Callable[[bytes, str], Awaitable[None]]
Synthesize = Callable[[str], Awaitable[Audio | None]]
# Hands audio on as it is made and returns the last of it, empty when nothing more is heard.
SynthesizeStreamed = Callable[[str, OnPiece], Awaitable[Audio | None]]
SendClip = Callable[[Clip], Awaitable[None]]


@dataclass(eq=False)
class _Piece:
    """One text being said: the audio ready to go, and the task making the rest."""

    text: str
    ready: deque[Audio] = field(default_factory=deque)
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    # Audio was handed on before the whole was made.
    began: bool = False
    task: asyncio.Task[Audio | None] | None = None

    async def on_piece(self, audio: bytes, content_type: str) -> None:
        self.began = True
        self.ready.append((audio, content_type))
        self.changed.set()


class SpeechQueue:
    def __init__(
        self,
        synthesize: Synthesize,
        send: SendClip,
        *,
        parallel: int = 3,
        streamed: SynthesizeStreamed | None = None,
    ) -> None:
        self._synthesize = synthesize
        self._streamed = streamed
        self._send = send
        self._slots = asyncio.Semaphore(max(1, parallel))
        # The clips not yet sent, oldest first: each leaves once sent, with its audio.
        self._made: deque[_Piece] = deque()
        self._more = asyncio.Event()
        self._closed = False
        self._sender: asyncio.Task[None] | None = None
        self.sent = 0
        # A clip could not be made twice: nothing after it was sent.
        self.cut_short = False
        # When the first clip went out (``time.monotonic``); None until then.
        self.first_sent_at: float | None = None
        # When the first piece was handed in, for the first sentence -> first audio time.
        self.first_added_at: float | None = None

    def add(self, text: str, *, streamed: bool = False) -> None:
        """Start making ``text``'s clip; it goes out after every clip added before it, and,
        ``streamed``, as it is made."""
        if self._closed:
            return
        if self.first_added_at is None:
            self.first_added_at = time.monotonic()
        piece = _Piece(text)
        piece.task = asyncio.create_task(self._make(piece, streamed=streamed))
        piece.task.add_done_callback(lambda _: piece.changed.set())
        self._made.append(piece)
        self._more.set()
        if self._sender is None:
            self._sender = asyncio.create_task(self._send_in_order())

    async def _ask(self, piece: _Piece, *, streamed: bool) -> Audio | None:
        if streamed and self._streamed is not None:
            return await self._streamed(piece.text, piece.on_piece)
        return await self._synthesize(piece.text)

    async def _make(self, piece: _Piece, *, streamed: bool) -> Audio | None:
        async with self._slots:
            started = time.monotonic()
            for attempt in range(2):
                try:
                    audio = await self._ask(piece, streamed=streamed)
                except Exception:
                    logger.warning("Live talk clip failed (attempt %s)", attempt + 1, exc_info=True)
                    audio = None
                if audio is not None:
                    return audio
                if piece.began or time.monotonic() - started >= RETRY_FAILED_WITHIN_SECONDS:
                    break
            return None

    async def _send_in_order(self) -> None:
        while True:
            if self._made:
                piece = self._made[0]
                await piece.changed.wait()
                if not self._made or self._made[0] is not piece:
                    continue  # taken back while it was being made (``drop_unsent``)
                if piece.ready:
                    await self._send_one(piece, piece.ready.popleft())
                    continue
                if piece.task is None or not piece.task.done():
                    piece.changed.clear()
                    continue
                self._made.popleft()
                audio = piece.task.result()
                if audio is None:
                    # Said without this sentence, the rest could mislead: the voice ends here.
                    self.cut_short = True
                    await self.cancel()
                    return
                if audio[0]:
                    await self._send_one(piece, audio)
                continue
            if self._closed:
                return
            self._more.clear()
            await self._more.wait()

    async def _send_one(self, piece: _Piece, audio: Audio) -> None:
        """One clip sent; the piece's words go with its first."""
        text, piece.text = piece.text, ""
        await self._send(Clip(self.sent, text, *audio))
        if self.first_sent_at is None:
            self.first_sent_at = time.monotonic()
        self.sent += 1

    def drop_unsent(self) -> list[str]:
        """Send none of the clips still waiting, and return their texts; pieces added after
        this are said. One partly said already is not said again."""
        dropped = list(self._made)
        self._made.clear()
        for piece in dropped:
            if piece.task is not None:
                piece.task.cancel()
        return [piece.text for piece in dropped if piece.text]

    async def finish(self) -> None:
        """No more pieces: wait until every clip added has been sent, or the voice stopped at
        one that could not be made (``cut_short``) or was interrupted (``cancel``)."""
        self._closed = True
        self._more.set()
        if self._sender is not None:
            # An interrupt (``cancel``) ends the sending: that is the turn's end, not an error.
            await asyncio.wait({self._sender})
            if not self._sender.cancelled():
                self._sender.result()

    async def cancel(self) -> None:
        """Stop every clip still being made and send nothing more."""
        self._closed = True
        pending = [p.task for p in self._made if p.task is not None and not p.task.done()]
        self._made.clear()
        current = asyncio.current_task()
        if self._sender is not None and not self._sender.done() and self._sender is not current:
            pending.append(self._sender)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
