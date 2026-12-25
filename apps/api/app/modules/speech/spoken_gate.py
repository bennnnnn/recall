"""What of a streaming reply may be said aloud: what the saved reply will keep.

The finalize pass takes sentences about the prompt out of a reply once it is written
(``prompt_leaks``); live talk has said them by then. So each sentence, as it ends, is put to
that same pass with what came before it, and what the pass adds to the kept text goes on to be
cut and spoken (``sentences.SentenceSplitter``), reworded where the pass rewords it ("Memory
says you're vegetarian." is said "You're vegetarian.").

A sentence is let through whole or not at all: its first words cannot say how it ends. That
costs the first audio the rest of its first sentence, about a tenth of a second as it streams."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Sequence

from app.modules.chat import decided_by_what_follows, kept_of_all, kept_so_far
from app.services.text.md_fence_scan import FenceMarker, read_fence_marker
from app.services.text.text_normalize import REPLY_SENTENCE_BREAK

# A sentence's end: a stop and its spaces, or a line's end. Not a stop inside closing marks
# ('"Yes." Next'): the pass reads both sides of it as one sentence, and so may drop both.
_SENTENCE_END = re.compile(rf"{REPLY_SENTENCE_BREAK.pattern}|\n")
# How much of the reply before a sentence is judged with it. Past it only the newest part is
# kept, so a long reply costs its length and never its square. The two lines put in its place
# stand for the opening, which alone is read for narration.
_JUDGED_CHARS = 1_500
_PAST_THE_OPENING = "Ok.\n\nOk.\n\n"
# What a line opens on, which says what it is: a quotation, a table, a list.
_LINE_LEAD = re.compile(r"[^\w\n]*")
_WORD = re.compile(r"\S+")


class SpokenGate:
    """``feed`` the reply as it streams; each call returns the text that may now be said.
    ``asked`` gives the user's lines, this one first; read only once a sentence would go."""

    def __init__(self, asked: Callable[[], Awaitable[Sequence[str]]]) -> None:
        self._asked = asked
        self._lines: Sequence[str] | None = None
        self._reply: list[str] = []
        # The sentences that ended, newest last: judged together, and what is kept of them.
        self._judged = ""
        self._kept = ""
        # The newest of them, waiting for the next one to say whether they are kept.
        self._waiting = ""
        self._sentence = ""
        self._line = ""
        self._fence: FenceMarker | None = None
        # What was let through, word by word.
        self._said: list[str] = []

    async def feed(self, token: str) -> str:
        unread = max(0, len(self._sentence) - 1)
        self._sentence += token
        out = ""
        while (cut := self._sentence_end(unread)) is not None:
            ended, self._sentence = self._sentence[:cut], self._sentence[cut:]
            unread = 0
            out += await self._ended(ended)
        self._said += out.split()
        return out

    async def rest(self, *, replaced: bool = False) -> str:
        """The reply ended: what is left of it to say. The pass, which never empties a reply,
        may keep of the whole what it took out of its start: what was said is then the saved
        reply's opening, and the rest of that is said too, unless another answer follows and
        this one is not saved (``replaced``)."""
        out = await self._ended(self._sentence, last=True) if self._sentence else ""
        self._sentence = ""
        if self._waiting:
            out += await self._newly_kept("")
        reply = "".join(self._reply)
        if replaced or not reply.strip():
            return out
        said = self._said + out.split()
        saved = kept_of_all(reply, *(self._lines or ()))
        if saved.split() == said:
            return out
        saved = kept_of_all(reply, *await self._user_lines())
        words = list(_WORD.finditer(saved))
        if [word.group() for word in words[: len(said)]] != said or len(words) == len(said):
            return out
        return f"{out} {saved[words[len(said)].start() :]}"

    def _sentence_end(self, unread: int) -> int | None:
        end = _SENTENCE_END.search(self._sentence, unread)
        return end.end() if end is not None else None

    async def _ended(self, sentence: str, *, last: bool = False) -> str:
        self._reply.append(sentence)
        in_fence = self._fence is not None
        self._line += sentence
        if sentence.endswith("\n") or last:
            self._read_fence(self._line.rstrip("\n"))
            self._line = ""
        if in_fence or self._fence is not None:
            # A fence's lines are the reply's own, whatever they hold.
            waited = await self._newly_kept("") if self._waiting else ""
            self._judged, self._kept = _PAST_THE_OPENING, _PAST_THE_OPENING.rstrip()
            return waited + sentence
        self._judged += sentence
        if not last and decided_by_what_follows(self._judged):
            self._waiting += sentence
            return ""
        return await self._newly_kept(sentence)

    def _read_fence(self, line: str) -> None:
        marker = read_fence_marker(line, lenient=True)
        if marker is not None and (self._fence is None or marker.closes(self._fence)):
            self._fence = marker if self._fence is None else None

    async def _newly_kept(self, sentence: str) -> str:
        """What the pass keeps now and did not before ``sentence`` (and any that waited)."""
        heard, self._waiting = (self._waiting + sentence).strip(), ""
        before, self._kept = self._kept, await self._filtered(self._judged)
        # Shorter or other than it was: what came since took a sentence already said with it.
        new = self._kept[len(before) :].lstrip() if self._kept.startswith(before) else ""
        if len(new.strip()) > len(heard):
            # Sentences it took off before are back as well: their turn is past.
            new = heard if new.rstrip().endswith(heard) else ""
        # A sentence that points back to one that went goes too: that one stays in view.
        if len(self._judged) > _JUDGED_CHARS and new.strip():
            await self._forget_the_oldest()
        # The space or line's end the pass takes off the end is where the splitter cuts.
        return new + (sentence[len(sentence.rstrip()) :] or " ")

    async def _forget_the_oldest(self) -> None:
        half = self._judged[-_JUDGED_CHARS // 2 :]
        end = _SENTENCE_END.search(half)
        cut = end.end() if end is not None and end.end() < len(half) else half.find(" ") + 1
        rest = half[cut:]
        line = self._judged[: -len(rest)].rpartition("\n")[2]
        lead = _LINE_LEAD.match(line)
        self._judged = _PAST_THE_OPENING + (lead.group() if lead else "") + rest
        self._kept = await self._filtered(self._judged)

    async def _filtered(self, text: str) -> str:
        kept = kept_so_far(text, *(self._lines or ()))
        if kept == text.rstrip() or self._lines is not None:
            return kept
        return kept_so_far(text, *await self._user_lines())

    async def _user_lines(self) -> Sequence[str]:
        if self._lines is None:
            self._lines = await self._asked()
        return self._lines
