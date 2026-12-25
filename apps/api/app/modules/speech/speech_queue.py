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
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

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


Synthesize = Callable[[str], Awaitable[tuple[bytes, str] | None]]
SendClip = Callable[[Clip], Awaitable[None]]


class SpeechQueue:
    def __init__(self, synthesize: Synthesize, send: SendClip, *, parallel: int = 3) -> None:
        self._synthesize = synthesize
        self._send = send
        self._slots = asyncio.Semaphore(max(1, parallel))
        # The clips not yet sent, oldest first: each leaves once sent, with its audio.
        self._made: deque[tuple[str, asyncio.Task[tuple[bytes, str] | None]]] = deque()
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

    def add(self, text: str) -> None:
        """Start making ``text``'s clip; it goes out after every clip added before it."""
        if self._closed:
            return
        if self.first_added_at is None:
            self.first_added_at = time.monotonic()
        self._made.append((text, asyncio.create_task(self._make(text))))
        self._more.set()
        if self._sender is None:
            self._sender = asyncio.create_task(self._send_in_order())

    async def _make(self, text: str) -> tuple[bytes, str] | None:
        async with self._slots:
            started = time.monotonic()
            for attempt in range(2):
                try:
                    audio = await self._synthesize(text)
                except Exception:
                    logger.warning("Live talk clip failed (attempt %s)", attempt + 1, exc_info=True)
                    audio = None
                if audio is not None:
                    return audio
                if time.monotonic() - started >= RETRY_FAILED_WITHIN_SECONDS:
                    break
            return None

    async def _send_in_order(self) -> None:
        while True:
            if self._made:
                text, task = self._made[0]
                await asyncio.wait({task})
                if not self._made or self._made[0][1] is not task:
                    continue  # taken back while it was being made (``drop_unsent``)
                self._made.popleft()
                audio = task.result()
                if audio is None:
                    # Said without this sentence, the rest could mislead: the voice ends here.
                    self.cut_short = True
                    await self.cancel()
                    return
                await self._send(Clip(self.sent, text, *audio))
                if self.first_sent_at is None:
                    self.first_sent_at = time.monotonic()
                self.sent += 1
                continue
            if self._closed:
                return
            self._more.clear()
            await self._more.wait()

    def drop_unsent(self) -> list[str]:
        """Send none of the clips still waiting, and return their texts; pieces added after
        this are said."""
        dropped = list(self._made)
        self._made.clear()
        for _, task in dropped:
            task.cancel()
        return [text for text, _ in dropped]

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
        pending = [task for _, task in self._made if not task.done()]
        self._made.clear()
        current = asyncio.current_task()
        if self._sender is not None and not self._sender.done() and self._sender is not current:
            pending.append(self._sender)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
