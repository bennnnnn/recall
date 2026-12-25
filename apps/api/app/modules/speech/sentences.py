# ruff: noqa: RUF001 - the full-width and curly stops of other scripts are matched below
"""A streaming reply cut into the pieces live talk speaks, as it is written.

Each piece goes to text-to-speech the moment it is whole, so the first audio follows the
first sentence, not the whole reply (``speech.live_turn``). A piece ends:

* at a sentence's stop (. ! ? … and the CJK, Ethiopic ``።`` and Devanagari ``।`` stops)
  followed by a space or a line's end, unless the stop is not a sentence's: a decimal point
  (3.5), a web address (example.com), an abbreviation (e.g., Dr., vs.), an initial (J. K.),
  a list's number ("1. Mix the flour"), or a stop followed by a word in lower case
  ("at 5 p.m. tomorrow");
* at a line's end, where a heading or a list item ends without a stop;
* at a clause's mark (, ; : and the Ethiopic comma ``፣``) in two cases: the reply's first
  piece once it has ``FIRST_CLAUSE_WORDS`` words, so the first audio starts sooner, and any
  piece past ``LONG_WORDS`` words, so no one clip takes long to make;
* at a space once a piece has ``MAX_WORDS`` words with no mark at all, so a reply written
  without stops is still said as it streams.

Each character is read once: a feed goes on from where the last one stopped (a character
whose meaning waits on the next one is read again with it), so a long reply costs its length,
never its length squared.

What is never spoken is left out here: a fenced code block (the thread shows it) and a
table's rows. A checked answer's card (an ``answer`` fence) is said: its value, as maths. Maths
inside ``$…$`` or ``\\(…\\)`` is never cut, whatever stops it holds.
"""

from __future__ import annotations

import re

from app.services.stem.answer_fence import ANSWER_FENCE_LANGS, ANSWER_HEADER_LINES
from app.services.text.md_fence_scan import FenceMarker, read_fence_marker

FIRST_CLAUSE_WORDS = 6
LONG_WORDS = 28
MAX_WORDS = 60

_STOPS = frozenset(".!?…。！？።।")
_CLAUSES = frozenset(",;:፣،")
_CLOSERS = frozenset("\"')]}»”’*_")
# Lower case, so "Dr." and "dr." are both found; each is a word that ends in a stop.
_ABBREVIATIONS = frozenset(
    """e.g i.e etc vs dr mr mrs ms st no fig approx ca cf al jr sr prof mt ft""".split()
)
_WORD_BEFORE = re.compile(r"([^\W\d_]+(?:\.[^\W\d_]+)*)\.$")
# Matched over one line's start up to its stop (``fullmatch`` with bounds, so no anchors).
_LIST_NUMBER = re.compile(r"\s*\d+\.")


def _table_row(line: str) -> bool:
    """A table's row, never said: a line opened and closed by "|". A row is cut only at its
    line's end, so the whole line is here; one only opened by "|" is prose ("|x| is the
    distance from zero.") and is said (review of #3194)."""
    row = line.strip()
    return len(row) > 1 and row.startswith("|") and row.endswith("|")


# An answer card's own lines that are no value: whether the server checked it, and every
# header the card reader knows ("notation: chemistry" was said aloud, review of #3111).
_CARD_FIELD = re.compile(r"^\s*verified\s*:", re.IGNORECASE)


def _card_header(line: str) -> bool:
    return bool(_CARD_FIELD.match(line)) or line.strip().casefold() in ANSWER_HEADER_LINES


def _is_stop(text: str, at: int) -> bool:
    """Whether the stop at ``text[at]`` ends a sentence; ``text[at + 1:]`` holds at least the
    character after it (a space or a line's end), or the text ends there."""
    char = text[at]
    if char != ".":
        return True
    # Only the stop's own word and line are read: never the whole text before it.
    line_start = text.rfind("\n", 0, at) + 1
    if _LIST_NUMBER.fullmatch(text, line_start, at + 1):
        return False
    word_start = max(line_start, at - 64)
    for space in (" ", "\t"):
        word_start = max(word_start, text.rfind(space, word_start, at) + 1)
    word = _WORD_BEFORE.search(text, word_start, at + 1)
    if word is not None:
        letters = word.group(1)
        if len(letters) == 1 and letters.isupper():
            return False
        if letters.lower() in _ABBREVIATIONS or "." in letters:
            return False
    after = at + 1
    while after < len(text) and text[after] in " \t":
        after += 1
    return not text[after : after + 1].islower()


class _Scan:
    """How far ``_cut`` has read the buffer's current piece, and what it read there."""

    __slots__ = ("at", "in_display", "in_maths", "in_row", "words", "written")

    def __init__(self) -> None:
        self.at = 0
        # The line being read is a table row (its first mark a "|"); None until that mark.
        # A row is never spoken, so it is cut only at its end: cut inside it, its tail was said.
        self.in_row: bool | None = None
        self.words = 0
        self.in_maths = False
        # Display maths ("$$" or "\\[" … "\\]"), which may run over lines.
        self.in_display = False
        # Something other than space came before: a newline here ends a piece.
        self.written = False


class Piece(str):
    """A piece to say, and whether it opens a line of the reply. The leak check judges each
    line alone, as it does the saved reply's (``chat.SpokenLeaks``)."""

    opens_line: bool

    def __new__(cls, text: str, *, opens_line: bool) -> Piece:
        piece = super().__new__(cls, text)
        piece.opens_line = opens_line
        return piece


class SentenceSplitter:
    """``feed`` the reply's tokens as they stream; each call returns the pieces now whole.
    ``flush`` returns what is left once the reply ends."""

    def __init__(self) -> None:
        self._buffer = ""
        self._pieces = 0
        self._at_line_start = True
        # The open fence's language ("answer", "python"); None outside a fence.
        # The open fence's opening line, and its language ("" for none); None outside one.
        self._opener: FenceMarker | None = None
        self._fence: str | None = None
        self._scan = _Scan()

    def feed(self, text: str) -> list[Piece]:
        self._buffer += text
        return self._take(final=False)

    def flush(self) -> list[Piece]:
        return self._take(final=True)

    def _take(self, *, final: bool) -> list[Piece]:
        out: list[Piece] = []
        while True:
            cut = self._cut()
            if cut is None:
                break
            piece, self._buffer = self._buffer[:cut], self._buffer[cut:]
            self._scan = _Scan()
            self._keep(piece, out)
        if final:
            rest, self._buffer = self._buffer, ""
            self._scan = _Scan()
            self._keep(rest, out)
        return out

    def _keep(self, piece: str, out: list[Piece]) -> None:
        opens_line = self._at_line_start or piece.lstrip(" \t").startswith("\n")
        spoken = self._spoken_lines(piece)
        if not spoken:
            self._at_line_start = opens_line or "\n" in piece
            return
        out.append(Piece(spoken, opens_line=opens_line))
        self._pieces += 1
        self._at_line_start = piece.endswith("\n")

    def _spoken_lines(self, piece: str) -> str:
        """The piece without the lines never spoken (code fences and what they hold, table
        rows), its lines joined by spaces."""
        kept: list[str] = []
        for line in piece.split("\n"):
            fence = read_fence_marker(line, lenient=True)
            if fence is not None and (self._opener is None or fence.closes(self._opener)):
                self._opener = fence if self._opener is None else None
                self._fence = fence.lang if self._opener is not None else None
                continue
            if self._fence in ANSWER_FENCE_LANGS and line.strip() and not _card_header(line):
                # The card's value is maths as LaTeX: said as maths (``spoken_reply``).
                kept.append(f"\\({line.strip()}\\).")
                continue
            if self._fence is not None or _table_row(line):
                continue
            if line.strip():
                kept.append(line.strip())
        return " ".join(kept).strip()

    def _cut(self) -> int | None:
        """Where the buffer's first whole piece ends (an index past its last character),
        or None while it is still being written. Reads on from where the last call stopped."""
        text = self._buffer
        scan = self._scan
        while scan.at < len(text):
            i = scan.at
            char = text[i]
            if char in "$\\" and i + 1 >= len(text):
                # "$$", "$5", "\\(" are told apart by the next character: read it with that.
                return None
            if text.startswith("$$", i):
                # Display maths' "$$" is one mark: toggled twice, it protected nothing, and
                # "$$a = 1. B$$" was cut at its full stop.
                scan.in_maths = scan.in_display = not scan.in_display
                scan.written = True
                if scan.in_row is None:
                    scan.in_row = False
                scan.at += 2
                continue
            if char == "$" and (scan.in_maths or not text[i + 1].isdigit()):
                # "$5" is money, not maths: a "$" before a digit opens nothing.
                scan.in_maths = not scan.in_maths
            elif text.startswith(("\\(", "\\)"), i):
                scan.in_maths = text[i + 1] == "("
            elif text.startswith(("\\[", "\\]"), i):
                scan.in_maths = scan.in_display = text[i + 1] == "["
            elif char == "\n" and not scan.in_display:
                # A newline inside display maths ("$$" or "\\[" on its own line) is no
                # piece's end: cut there, "$$" and "\\frac{1}{2}" were said raw.
                scan.in_row = None
                if scan.written:
                    return i + 1
            elif scan.in_row:
                pass
            elif not scan.in_maths and self._fence is None and char in _STOPS | _CLAUSES:
                end = i + 1
                while end < len(text) and text[end] in _CLOSERS:
                    end += 1
                if end >= len(text):
                    # Whether it ends a sentence waits for the character after it (at the
                    # reply's end, ``flush`` takes the rest whole): read it again then.
                    return None
                if text[end].isspace():
                    if char in _STOPS and _is_stop(text, i):
                        return end
                    if char in _CLAUSES and self._clause_ends(scan.words):
                        return end
            elif char.isspace() and i and not text[i - 1].isspace():
                scan.words += 1
                in_maths = scan.in_maths or scan.in_display or self._fence is not None
                if scan.words >= MAX_WORDS and not in_maths:
                    # A run with no mark at all: said in pieces, not held to the reply's end.
                    return i + 1
            if not char.isspace():
                scan.written = True
                if scan.in_row is None:
                    scan.in_row = char == "|"
            scan.at += 1
        return None

    def _clause_ends(self, words: int) -> bool:
        first = self._pieces == 0 and words + 1 >= FIRST_CLAUSE_WORDS
        return first or words + 1 >= LONG_WORDS
