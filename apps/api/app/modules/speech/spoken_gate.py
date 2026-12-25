"""What of a streaming reply may be said aloud: what the saved reply will keep.

The finalize pass takes sentences about the prompt out of a reply once it is written
(``prompt_leaks``); live talk has said them by then. So each sentence, as it ends, is put to
that same pass with what came before it, and what the pass adds to the kept text goes on to be
cut and spoken (``sentences.SentenceSplitter``), reworded where the pass rewords it ("Memory
says you're vegetarian." is said "You're vegetarian.").

The first audio does not wait for a sentence: a clause goes on where the splitter would cut
one, unless the words so far could be the start of a sentence that goes. A clause already said
cannot be taken back; the rest of its sentence is then left out."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Sequence

from app.modules.chat import (
    clause_may_leak,
    decided_by_what_follows,
    kept_of_all,
    kept_so_far,
)
from app.modules.speech.sentences import FIRST_CLAUSE_WORDS, LONG_WORDS, MAX_WORDS
from app.services.text.md_fence_scan import FenceMarker, read_fence_marker

# Where the pass itself splits a reply: a stop and its spaces, or a line's end.
_SENTENCE_END = re.compile(r"(?<=[.!?…]) +|\n")
# A clause's mark, a stop the pass does not split at (another script's, or one in quotes), or a
# word's end.
_CLAUSE_END = re.compile(r"(?P<mark>[,;:፣،])\s|(?P<stop>[።।]|[.!?…][\"'”»)\]*_]+)\s|\s")
# A stop and its closing marks may have come before their space: this much is read again.
_LONGEST_STOP = 6
# What a line opens on, which says what it is: a quotation, a table, a list.
_LINE_LEAD = re.compile(r"[^\w\n]*")
# How much of the reply before a sentence is judged with it. Past it only the newest part is
# kept, so a long reply costs its length and never its square. The two lines put in its place
# stand for the opening, which alone is read for narration.
_JUDGED_CHARS = 1_500
_PAST_THE_OPENING = "Ok.\n\nOk.\n\n"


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
        # The words of the sentence being written that were said already, as clauses.
        self._clause = 0
        self._passed = False

    async def feed(self, token: str) -> str:
        unread = max(0, len(self._sentence) - _LONGEST_STOP)
        self._sentence += token
        out = ""
        while (end := _SENTENCE_END.search(self._sentence, unread)) is not None:
            ended, self._sentence = self._sentence[: end.end()], self._sentence[end.end() :]
            unread = 0
            out += await self._ended(ended)
        return out + self._clauses(unread)

    async def rest(self) -> str:
        """The reply ended: what is left of it to say, or, with nothing said at all, what the
        saved reply holds (it is never emptied; silence would read as a failure)."""
        out = await self._ended(self._sentence, last=True) if self._sentence else ""
        self._sentence = ""
        if self._waiting:
            out += await self._newly_kept("")
        reply = "".join(self._reply)
        if self._passed or not reply.strip():
            return out
        return kept_of_all(reply, *await self._user_lines())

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
            said, self._clause = sentence[self._clause :], 0
            self._passed = self._passed or bool(said.strip())
            return waited + said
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
        heard, said = (self._waiting + sentence).strip(), self._clause
        self._clause, self._waiting = 0, ""
        before, self._kept = self._kept, await self._filtered(self._judged)
        # Shorter or other than it was: what came since took a sentence already said with it.
        new = self._kept[len(before) :] if self._kept.startswith(before) else ""
        new = new.lstrip()
        if len(new.strip()) > len(heard):
            # Sentences it took off before are back as well: their turn is past.
            new = heard if new.rstrip().endswith(heard) else ""
        clause = sentence[:said].lstrip()
        if clause:
            new = new[len(clause) :] if new.startswith(clause) else ""
        self._passed = self._passed or bool(new.strip())
        if len(self._judged) > _JUDGED_CHARS:
            await self._forget_the_oldest()
        # The space or line's end the pass takes off the end is where the splitter cuts.
        return new + (sentence[len(sentence.rstrip()) :] or " ")

    async def _forget_the_oldest(self) -> None:
        half = self._judged[-_JUDGED_CHARS // 2 :]
        cut = _SENTENCE_END.search(half)
        if cut is None or cut.end() == len(half):
            return  # one sentence longer than that: judged whole
        rest = half[cut.end() :]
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

    def _clauses(self, unread: int) -> str:
        """The clauses of the sentence being written that ended in its text from ``unread``."""
        text = self._sentence
        # A mark inside maths is no clause's.
        if self._waiting or self._fence is not None or "$" in text or "\\" in text:
            return ""
        start = self._clause
        for end in _CLAUSE_END.finditer(text, max(start, unread)):
            words = len(text[self._clause : end.end()].split())
            enough = LONG_WORDS if self._passed else FIRST_CLAUSE_WORDS
            whole = end["stop"] or (end["mark"] and words >= enough) or words >= MAX_WORDS
            if whole and not clause_may_leak(text[: end.end()], line=self._line):
                self._clause = end.end()
                self._passed = True
        return text[start : self._clause]
