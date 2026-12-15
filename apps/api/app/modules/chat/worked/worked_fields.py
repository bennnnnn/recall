"""Where a ``` worked record's fields split: every "|" that is not the maths' own."""

from __future__ import annotations

import itertools
import re

# A bar a sizing command draws: \\right| of an evaluation, \\Big|, \\vert.
_SIZED_BAR = re.compile(r"\\(?:right|left|middle|[bB]igg?[lrm]?)[ \t]*\|$")
_SIZED_REACH = 12
# From where its blanks open (quadratic from each blank of a long run, the regex scan of
# 2026-12-14).
_TRAILING_BARS = re.compile(r"(?<![ \t])(?<![ \t]\|)(?:[ \t]+\|)+[ \t]*$")


def separators(text: str) -> list[int]:
    """Where a record's fields split: every "|" that is not the maths'. A bar is the maths'
    inside brackets (P(A|B), \\frac{x|x-5|}{…}, \\{x | x > 0\\}) or as a tight pair around
    something (|x|, |-5|, \\ln|x|): split there, "\\ln|x| + C" lost its x and the card ended at
    \\ln (2026-11-13). Every other bar splits, "||" an empty field and "v |3.33" included."""
    bars = [at for at, char in enumerate(text) if char == "|"]
    maths = set(_paired_bars(text, bars))
    maths.update(_bars_in_closed_brackets(text, bars))
    maths.update(at for at in bars if _SIZED_BAR.search(text[max(0, at - _SIZED_REACH) : at + 1]))
    return [at for at in bars if at not in maths]


def _bars_in_closed_brackets(text: str, bars: list[int]) -> set[int]:
    """The bars inside a bracket that closes later on the line. One that never closes holds
    no maths to keep whole: "\\mathrm{m/s | m/s | east" left its brace open, and the unit
    and the note went into the card's value (the owner's chat, 2026-11-20). The brackets are
    matched once for the line, not again for each bar (CX-2)."""
    opened: list[int] = []
    # +1 just inside each closed bracket, -1 at its closer: a running sum over 0 is inside.
    marks = [0] * (len(text) + 1)
    for index, char in enumerate(text):
        if char in "([{":
            opened.append(index)
        elif char in ")]}" and opened:
            marks[opened.pop() + 1] += 1
            marks[index] -= 1
    depth = list(itertools.accumulate(marks))
    return {at for at in bars if depth[at] > 0}


def _paired_bars(text: str, bars: list[int]) -> list[int]:
    """Bars that close around something: |x|, opened and closed against what they hold. Two
    bars between words on both sides ("v|3.33|m/s") are a record's separators, written tight."""
    paired: list[int] = []
    taken: set[int] = set()
    for opening, closing in itertools.pairwise(bars):
        before = text[opening - 1] if opening else " "
        after = text[closing + 1] if closing + 1 < len(text) else " "
        if (
            opening not in taken
            and closing > opening + 1
            and not text[opening + 1].isspace()
            and not text[closing - 1].isspace()
            and not (before.isalnum() and after.isalnum())
        ):
            paired += [opening, closing]
            taken.update((opening, closing))
    return paired


def answer_fields(values: list[str]) -> list[str]:
    """An answer's symbol, value, unit and note, a sentence moved to the note. A model wrote
    "answer: 2.40\\,\\Omega | $R_3$ is the load" (its value in the symbol's place) and "answer:
    x = \\frac{\\pi}{6}, \\frac{5\\pi}{6}\\,\\mathrm{rad} | $\\frac{7\\pi}{6}$ is the one that
    slipped", and the card read "$R_3$ is the load" and the right value stood above it as a
    loose line (500-turn chat test, 2026-12-03, aisha#35, leo#41). A card holds a value; the
    words are its note."""
    symbol, value, unit, note = [*values, "", "", "", ""][:4]
    if VALUE_FIELD.match(symbol) and not value:
        symbol, value = "", symbol
    elif VALUE_FIELD.match(symbol) and _sentence(value):
        symbol, value, note = "", symbol, _note(value, note)
    if _sentence(unit):
        unit, note = "", _note(unit, note)
    return [symbol, value, unit, note]


# A field that writes a value, never a unit: it opens as a number does ("-1", ".5",
# "2.5\\times10^{3}", "5, -1", "1/2") or with a fraction or root ("\\frac{1}{2}").
VALUE_FIELD = re.compile(r"[-+\u2212]?\s*(?:\d|\.\d|\\(?:d?frac|sqrt)(?![A-Za-z]))")
# Maths set in a field ("$R_3$"), and the words around it, in any language.
_INLINE_MATHS = re.compile(r"\$[^$]+\$")
_WORD = re.compile(r"[^\W\d_]{2,}")


def _note(*parts: str) -> str:
    """The note the words moved to, within the record's note field (160 characters): a long
    sentence never costs the answer its value (review of #2747)."""
    joined = "; ".join(part for part in parts if part)
    return joined if len(joined) <= _NOTE_CHARS else joined[: _NOTE_CHARS - 1].rstrip() + "…"


_NOTE_CHARS = 160


def _sentence(field: str) -> bool:
    """Words around maths set in a closed ``$…$`` ("$R_3$ is the load"): a sentence, never a
    value or a unit ("rad", "m/s", "km per hour", "metros por segundo", "cm slant height",
    "51.3° north of west", and "$ per hour", a dollar sign that is the unit)."""
    if not _INLINE_MATHS.search(field) or VALUE_FIELD.match(field):
        return False
    return len(_WORD.findall(_INLINE_MATHS.sub(" ", field))) >= 2


def split_fields(text: str, count: int) -> list[str]:
    """``count`` fields at most; the last keeps any further ``|``. A field of nothing but
    bars is empty: "1/5 | | |" put a "(|)" after the card's value."""
    pieces, start = [], 0
    for cut in separators(text)[: max(0, count - 1)]:
        pieces.append(text[start:cut])
        start = cut + 1
    # The last field keeps any further bar, but not one the record ends on ("north |"); a
    # bar that closes an absolute value (``| x_2 - x_1 |``) pairs with one before it.
    last = text[start:]
    pieces.append(_TRAILING_BARS.sub("", last) if last.count("|") % 2 else last)
    return [value.strip() if value.strip(" \t|") else "" for value in pieces]
