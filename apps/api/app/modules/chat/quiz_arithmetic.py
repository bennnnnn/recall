# ruff: noqa: RUF001, RUF002 -- the module reads the times and minus signs as cards write them.
"""A quiz card's own arithmetic holds: the option it marks is the value its working reaches.

Physics QA round 2 (2026-12-02): a practice card asked a car braking from 15 m/s to a stop in
3.0 s, explained "s = 0.5 * (15 + 0) * 3 = 45 m" and marked 45 m right; 0.5 × 15 × 3 is
22.5 m, an option the card also offered. The learner who worked it out correctly was told
they were wrong.

So the last line of arithmetic a card's explanation writes (an expression, then the value
it says it comes to) is worked out here. When that line is the explanation's last word and
holds, the card marks the one option holding its value, in its unit (a card whose working
reached 75 m had marked 150 m). When its stated value is not what an expression of numbers
alone comes to (beyond the rounding it is written to), and exactly one option holds the
value the expression does come to, the card marks that option and its explanation says that
value: the expression is the working, its stated result the slip. Any other card is left as
written: no arithmetic, a step before the answer, a pick named by letter, a unit converted,
or no one option holding the worked value.
"""

from __future__ import annotations

import re
from itertools import pairwise
from typing import Any

from app.modules.chat.quiz_values import Value, read_value
from app.modules.chat.worked.tex_arithmetic import evaluate, plain_arithmetic
from app.modules.chat.worked.working_numbers import rounds_to

# The pieces of an explanation a chain of "=" runs within: a line, a sentence or a clause.
# A sentence's stop is one after a digit too ("x = 3 + 4 = 7. 7 x 2 = 14"; review of #2715).
_SEGMENTS = re.compile(r"\n|;|(?<=[.!?])\s+(?=[A-Z])|(?<=\d)\.\s+")
_EQUALS = re.compile(r"=|≈|\\approx(?![A-Za-z])")
# A stated result: the number a side opens with, its sign and places.
_RESULT = re.compile(r"\s*\$?\s*(?P<number>[-−]?\d+(?:\.\d+)?)")
# A left side of numbers alone: digits, operators, brackets and TeX's arithmetic. A letter left
# after them is a unit or a symbol ("3 x 500 g = 1.5 kg" converts; "2x = 6" is algebra).
_TEX_ARITHMETIC = re.compile(
    r"\\(?:times|cdot|div|frac|dfrac|sqrt|left|right|,|;|!|quad)(?![A-Za-z])|[\d\s.+\-−*/^×÷(){}\[\]]"
)
# What may follow a stated result for its number to be the whole of it: nothing, a stop, or a
# unit. A comma's digits, a power, a fraction or a percent make it another number ("3,000",
# "2.45 x 10^3", "1/4", "25%"), and words another reading ("10 in binary").
_AFTER_RESULT = re.compile(
    r"\s*(?:\\[,;]\s*)?(?P<unit>\\(?:text|mathrm)\{[^{}]*\}|[A-Za-zµΩ°²³/]{1,6})?\s*(?:[.;,)](?!\d)\s*|\$|$)"
)
# An operation between numbers: a side with none is a number, never working. A product
# written by brackets counts: "2(3)", "2\\pi(0.2)", "(2)(5)".
_OPERATION = re.compile(
    r"[-+*/^×÷]|\\(?:times|cdot|frac|div|sqrt)(?![A-Za-z])|(?:\d|\\pi|\))\s*+\("
)
_OPTION_NUMBER = re.compile(r"[-−]?\d+(?:\.\d+)?")


def _close(value: float, written: str) -> bool:
    """``value`` rounds to ``written`` at the places it is written to."""
    return rounds_to(value, written.replace("−", "-"), noise=1e-12)


def _last_line(explanation: str) -> tuple[float, re.Match[str], int, bool] | None:
    """The explanation's last line of arithmetic: (the value its expression comes to, the
    stated number, where the number's side begins, whether the expression is numbers alone);
    None when it has none."""
    found: tuple[float, re.Match[str], int, bool] | None = None
    at = 0
    for segment in _SEGMENTS.split(explanation):
        start = explanation.find(segment, at)
        at = start + len(segment)
        text = segment.replace("$", " ")
        cuts = [0, *(m.end() for m in _EQUALS.finditer(text))]
        ends = [*(m.start() for m in _EQUALS.finditer(text)), len(text)]
        sides = list(zip(cuts, ends, strict=True))
        for (left_start, left_end), (right_start, _right_end) in pairwise(sides):
            left = text[left_start:left_end]
            if _OPERATION.search(left) is None:
                continue
            if text[left_end:right_start].strip() != "=":
                continue  # a result after "≈" is an estimate, held to no places
            plain = plain_arithmetic(left)
            value = evaluate(plain) if plain is not None else None
            result = _RESULT.match(text, right_start)
            if value is None or result is None or not _whole_result(text, result.end()):
                continue
            bare = not _TEX_ARITHMETIC.sub("", left).strip()
            found = (value, result, start, bare)
    return found


def last_arithmetic(explanation: str) -> tuple[float, str, str, int] | None:
    """The explanation's last line of arithmetic as (the value its numbers come to, the number
    it says that is, the side it works out, where its line begins), or None when it has none."""
    line = _last_line(explanation)
    if line is None:
        return None
    value, result, start, _bare = line
    text = explanation.replace("$", " ")
    side = text[start : start + result.start()].rsplit("=", 1)[0]
    left = _EQUALS.split(side)[-1]
    return value, result["number"].replace("−", "-"), left, start


def _whole_result(text: str, end: int) -> bool:
    """The stated result's number is the whole of it: a unit or a stop after it, no more."""
    after = _AFTER_RESULT.match(text, end)
    if after is None:
        return False
    unit = after["unit"] or ""
    # A plain word after the number is no unit ("10 in binary", "45 apples"): only a short
    # unit, or one the card writes as TeX.
    return unit.startswith("\\") or len(unit) <= 3


def _unit_after(text: str) -> str:
    """The unit written after a number, plain: "m", "kg", "" for none."""
    found = re.match(r"\s*(?:\\[,;]\s*)?(?:\\(?:text|mathrm)\{([^{}]*)\}|([A-Za-zµΩ°²³/]*))", text)
    return ((found[1] or found[2] or "") if found else "").strip()


def working_misses(card: dict[str, Any]) -> bool:
    """The explanation's own working ends on a value that is none of the options, every one
    of which is a number in that working's unit: the card contradicts itself, whatever it
    marks. Live (2026-12-03): "mass = 2.976 × 18.015 = 53.6 g" under options 54.1, 27.1,
    9.0 and 18.0 g, keyed 54.1 g; the learner who worked out 53.6 g found no option."""
    options, explanation = card.get("options"), card.get("explanation")
    if not isinstance(options, list) or not options or not isinstance(explanation, str):
        return False
    if not all(isinstance(option, str) for option in options):
        return False
    line = _last_line(explanation)
    if line is None:
        return False
    value, result, start, _bare = line
    after = explanation[start + result.end() :]
    tail = _AFTER_RESULT.match(after)
    # Its last word, and right: a step, or a slip the card mends, is no contradiction.
    if tail is None or after[tail.end() :].strip(" $.\n") or not _close(value, result["number"]):
        return False

    unit = _unit_after(after)
    # Each option read whole ("1,000", "\\frac{22}{5}", "4π" are no first digit run), one
    # value in the working's unit, or the card is not judged (review of #2745).
    values = [read_value(option) for option in options]
    if any(read is None or len(read.numbers) != 1 or read.unit != unit for read in values):
        return False
    return not any(read is not None and _holds(value, read) for read in values)


def _holds(value: float, read: Value) -> bool:
    """An option's one value is the working's: rounded to its places when written as a
    decimal, else equal ("1/4", "\\sqrt{14} - 1" are no decimal to round)."""
    number, written = read.numbers[0], read.written[0]
    if _OPTION_NUMBER.fullmatch(written):
        return _close(value, written)
    return abs(value - number) <= 1e-9 * max(1.0, abs(number))


def held_arithmetic(card: dict[str, Any]) -> dict[str, Any] | None:
    """The card with the option its explanation's arithmetic reaches marked, and that value
    in the explanation; None to leave it as written (the module docstring)."""
    options, explanation = card.get("options"), card.get("explanation")
    if not isinstance(options, list) or not all(isinstance(o, str) for o in options):
        return None
    given = card.get("answer")
    if not isinstance(explanation, str) or not isinstance(given, int) or isinstance(given, bool):
        return None
    line = _last_line(explanation)
    if line is None:
        return None
    value, result, start, bare = line
    unit = _unit_after(explanation[start + result.end() :])
    holding = [
        index
        for index, option in enumerate(options)
        if (number := _OPTION_NUMBER.search(option)) is not None
        and _close(value, number[0])
        and _unit_after(option[number.end() :]) == unit
    ]
    # The explanation names its pick by letter ("so the answer is B", "Option B"): moved, the
    # words would contradict the card (review of #2715).
    letter = chr(ord("A") + given) if 0 <= given < 26 else ""
    picked = rf"\b(?:option|choice|answer|is)\s*\(?{letter}\)?(?![A-Za-z])|\({letter}\)"
    if len(holding) != 1 or (letter and re.search(picked, explanation, re.IGNORECASE)):
        return None
    right = holding[0]
    if _close(value, result["number"]):
        # The working holds and reaches one option, but another is marked (rerun of #2715:
        # "0.5 x (30 + 0) x 5 = 75 m" marked 150 m). The card marks the one it works out to,
        # only when that line is the explanation's last word: "Discount = 0.25 x 80 = 20, so
        # the sale price is $60" reaches a step, not its answer (review of #2723).
        after = explanation[start + result.end() :]
        tail = _AFTER_RESULT.match(after)
        # Nothing but its unit and a stop may follow: "= 9 cm². A cube has six faces, so
        # multiply by six" reaches a step (review of #2723).
        if right == given or tail is None or after[tail.end() :].strip(" $.\n"):
            return None
        return {**card, "answer": right}
    if not bare:
        return None  # a slip in working with units may be a conversion: left as written
    stated = result["number"]
    # The slip said again later ("So the car travels 45 m"): fixed once, the explanation
    # would contradict itself. Left as written.
    later = explanation[start + result.end() :]
    if re.search(rf"(?<![\d.]){re.escape(stated)}(?![\d.])", later):
        return None
    written = _OPTION_NUMBER.search(options[right])
    if written is None:
        return None
    # The segment's text had its "$" blanked one for one: its offsets are the explanation's.
    begin, end = start + result.start("number"), start + result.end("number")
    fixed = explanation[:begin] + written[0] + explanation[end:]
    return {**card, "answer": right, "explanation": fixed}
