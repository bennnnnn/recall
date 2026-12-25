"""What of a streaming reply may be said aloud: what the saved reply will keep.

The finalize pass takes sentences about the prompt out of a reply once it is written
(``prompt_leaks``); live talk has said them by then. So each sentence, as it ends, is put to
that same pass with everything before it, and only what the pass keeps goes on to be cut and
spoken (``sentences.SentenceSplitter``).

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

# Where the pass itself splits a reply: a stop and its spaces, or a line's end.
_SENTENCE_END = re.compile(r"(?<=[.!?…]) +|\n")
_CLAUSE_END = re.compile(r"[,;:፣،]\s")
# A sentence's stop in a script whose words the pass never reads.
_OTHER_STOP = re.compile(r"[።।]\s")


class SpokenGate:
    """``feed`` the reply as it streams; each call returns the text that may now be said.
    ``asked`` gives the user's lines, this one first; read only once a sentence would go."""

    def __init__(self, asked: Callable[[], Awaitable[Sequence[str]]]) -> None:
        self._asked = asked
        self._lines: Sequence[str] | None = None
        self._ended = ""
        # Sentences that ended and wait for the next one to say whether they are kept.
        self._waiting: list[str] = []
        self._sentence = ""
        # How much of the oldest sentence here was said already, as a clause.
        self._clause = 0
        self._passed = False

    async def feed(self, token: str) -> str:
        unread = max(0, len(self._sentence) - 1)
        self._sentence += token
        out = ""
        while (end := _SENTENCE_END.search(self._sentence, unread)) is not None:
            ended, self._sentence = self._sentence[: end.end()], self._sentence[end.end() :]
            unread = 0
            self._ended += ended
            self._waiting.append(ended)
            if not decided_by_what_follows(self._ended):
                out += await self._kept()
        return out + self._clause_said()

    async def rest(self) -> str:
        """The reply ended: what is left of it to say, or, with nothing said at all, what the
        saved reply holds (it is never emptied; silence would read as a failure)."""
        if self._sentence:
            self._ended += self._sentence
            self._waiting.append(self._sentence)
            self._sentence = ""
        out = await self._kept()
        if self._passed or not self._ended.strip():
            return out
        return kept_of_all(self._ended, *await self._user_lines())

    async def _kept(self) -> str:
        """Of the sentences waiting, those the saved reply keeps, as they were written."""
        waiting, self._waiting = self._waiting, []
        said, self._clause = self._clause, 0
        kept = kept_so_far(self._ended)
        if kept != self._ended.rstrip():
            kept = kept_so_far(self._ended, *await self._user_lines())
        out: list[str] = []
        for at in range(len(waiting) - 1, -1, -1):
            sentence = waiting[at]
            words = sentence.strip()
            if kept.endswith(words):
                kept = kept[: len(kept) - len(words)].rstrip()
                out.append(sentence[said:] if at == 0 else sentence)
            elif "\n" in sentence:
                out.append("\n")
        text = "".join(reversed(out))
        self._passed = self._passed or bool(text.strip())
        return text

    async def _user_lines(self) -> Sequence[str]:
        if self._lines is None:
            self._lines = await self._asked()
        return self._lines

    def _clause_said(self) -> str:
        if self._waiting or not self._sentence[-1:].isspace():
            return ""
        text = self._sentence[self._clause :]
        # A mark inside maths is no clause's.
        if "$" in self._sentence or "\\" in self._sentence:
            return ""
        words = len(text.split())
        enough = LONG_WORDS if self._passed else FIRST_CLAUSE_WORDS
        whole = _OTHER_STOP.fullmatch(text[-2:]) or (
            words >= enough and _CLAUSE_END.fullmatch(text[-2:])
        )
        if not (whole or words >= MAX_WORDS) or clause_may_leak(self._sentence):
            return ""
        self._clause = len(self._sentence)
        self._passed = True
        return text
