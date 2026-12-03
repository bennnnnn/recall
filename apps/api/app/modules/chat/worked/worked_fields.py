"""Where a ``` worked record's fields split: every "|" that is not the maths' own."""

from __future__ import annotations

import itertools
import re

# A bar a sizing command draws: \\right| of an evaluation, \\Big|, \\vert.
_SIZED_BAR = re.compile(r"\\(?:right|left|middle|[bB]igg?[lrm]?)[ \t]*\|$")
_SIZED_REACH = 12
_TRAILING_BARS = re.compile(r"(?:[ \t]+\|)+[ \t]*$")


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
    if _VALUE_START.match(symbol) and (not value or _sentence(value)):
        symbol, value, unit, note = "", symbol, "", "; ".join(filter(None, (value, unit, note)))
    if _sentence(unit):
        unit, note = "", "; ".join(filter(None, (unit, note)))
    return [symbol, value, unit, note]


# A value's start: a number, a sign before one, a fraction or a root.
_VALUE_START = re.compile(r"[-+\u2212]?\s*(?:\d|\.\d|\\(?:d?frac|sqrt)(?![A-Za-z]))")
# A word in a field, a LaTeX command's name and a \text or \mathrm argument left out.
_PLAIN_WORD = re.compile(r"(?<![\\A-Za-z])[A-Za-z]{3,}\b")
_COMMAND = re.compile(r"\\(?:text|mathrm|operatorname)\{[^{}]*\}|\\[A-Za-z]+")
# The words a unit is written in ("km per hour", "square units", "cubic metres").
_UNIT_WORDS = frozenset(
    "units unit per square cubic hour hours second seconds minute minutes degree degrees "
    "metres meters litres liters year years day days month months week weeks".split()
)


def _sentence(field: str) -> bool:
    """Words around the maths ("$R_3$ is the load", "the one that slipped"), never a value or
    a unit ("rad", "m/s", "km per hour", "square units", "51.3° north of west", and "cm slant
    height", a unit with what it measures, which the unit's own reading trims)."""
    if _VALUE_START.match(field):
        return False
    words = _PLAIN_WORD.findall(_COMMAND.sub(" ", field))
    plain = sum(word.lower() not in _UNIT_WORDS for word in words)
    # Maths set in words ("$R_3$ is the load") or a phrase of its own.
    return (plain >= 2 and "$" in field) or plain >= 3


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
