# ruff: noqa: RUF001, RUF002 -- the module reads the times and minus signs as cards write them.
"""A quiz card's own arithmetic holds: the option it marks is the value its working reaches.

Physics QA round 2 (2026-12-02): a practice card asked a car braking from 15 m/s to a stop in
3.0 s, explained "s = 0.5 * (15 + 0) * 3 = 45 m" and marked 45 m right; 0.5 × 15 × 3 is
22.5 m, an option the card also offered. The learner who worked it out correctly was told
they were wrong.

So the last line of arithmetic a card's explanation writes (an expression of numbers alone,
then the value it says it comes to) is worked out here. When the value it states is not
what the expression comes to (beyond the rounding it is written to), and exactly one option
holds the value the expression does come to, the card marks that option and its explanation
says that value. The expression is the working; its stated result is the slip, which the
working contradicts. Any other card is left as written: no arithmetic in its explanation, a
result that holds, or no option that holds the worked value.
"""

from __future__ import annotations

import re
from itertools import pairwise
from typing import Any

from app.modules.chat.tex_arithmetic import evaluate, plain_arithmetic

# The pieces of an explanation a chain of "=" runs within: a line, a sentence or a clause.
_SEGMENTS = re.compile(r"\n|;|(?<=[.!?])\s+(?=[A-Z])")
_EQUALS = re.compile(r"=|≈|\\approx(?![A-Za-z])")
# A stated result: the number a side opens with, its sign and places.
_RESULT = re.compile(r"\s*\$?\s*(?P<number>[-−]?\d+(?:\.\d+)?)")
# An operation between numbers: a side with none is a number, never working.
_OPERATION = re.compile(r"[-+*/^×÷]|\\(?:times|cdot|frac|div|sqrt)(?![A-Za-z])|\d\s*\(")
_OPTION_NUMBER = re.compile(r"[-−]?\d+(?:\.\d+)?")


def _close(value: float, written: str) -> bool:
    """``value`` rounds to ``written`` at the places it is written to."""
    places = len(written.partition(".")[2])
    number = float(written.replace("−", "-"))
    return bool(abs(value - number) <= 0.5 * 10.0**-places * (1 + 1e-9) + 1e-12)


def _last_slip(explanation: str) -> tuple[float, re.Match[str], int] | None:
    """The explanation's last line of arithmetic, when its stated result is not what its
    expression comes to: (the worked value, the stated number, where the number's side
    begins); None when its last such line holds, or it has none."""
    found: tuple[float, re.Match[str], int] | None = None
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
            plain = plain_arithmetic(left)
            value = evaluate(plain) if plain is not None else None
            result = _RESULT.match(text, right_start)
            if value is None or result is None:
                continue
            found = None if _close(value, result["number"]) else (value, result, start)
    return found


def held_arithmetic(card: dict[str, Any]) -> dict[str, Any] | None:
    """The card with the option its explanation's arithmetic reaches marked, and that value
    in the explanation; None to leave it as written (the module docstring)."""
    options, explanation = card.get("options"), card.get("explanation")
    if not isinstance(options, list) or not all(isinstance(o, str) for o in options):
        return None
    if not isinstance(explanation, str):
        return None
    slip = _last_slip(explanation)
    if slip is None:
        return None
    value, result, start = slip
    holding = [
        index
        for index, option in enumerate(options)
        if (number := _OPTION_NUMBER.search(option)) is not None and _close(value, number[0])
    ]
    if len(holding) != 1:
        return None
    right = holding[0]
    written = _OPTION_NUMBER.search(options[right])
    if written is None:
        return None
    # The segment's text had its "$" blanked one for one: its offsets are the explanation's.
    begin, end = start + result.start("number"), start + result.end("number")
    fixed = explanation[:begin] + written[0] + explanation[end:]
    return {**card, "answer": right, "explanation": fixed}
