"""The numbers a question writes that a model's setup of it never used.

A reading that agrees with the reply can still be the same misreading (both took the
question to be a simpler one): a number the question states and no answer is worked out
from is the plainest sign of that. A reading is trusted as a second, independent one
(``chat.formal_turn``, the owner's rule of 2026-12-18) only when it leaves none out.

Not a value of the problem, so never left out: an item's number ("Question 2"), a unit's
power ("m/s^2"), a digit inside a name ("H2O", "v0"), the precision an answer is asked to
("to 2 decimal places"), and an angle whose sine, cosine or tangent the question gives and
the setup used ("37" in "sin 37° = 0.6" when the setup uses 0.6). Never the reverse: a
setup that takes sin 37° itself for the question's 0.6 works another value (a ramp's 6.34
m/s for the book's 6.32; Haiku, 2026-12-18).
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from app.services.formal.evidence import fold_evidence, number_tokens, parse_number
from app.services.stem.problem_followup import item_number
from app.services.stem.school_rounding import asked_rounding

# A trigonometric value a question writes rounds its angle's sine, cosine or tangent.
_TRIG_SLACK = 0.01
# Of several precisions asked ("to 2 d.p. ... to 3 s.f."), each one's span is read out.
_MOST_ROUNDINGS = 4


def numbers_left_out(question: str, used: Iterable[float]) -> tuple[str, ...]:
    """Each number ``question`` writes that is none of ``used`` (the setup's values, as the
    question writes them), as the question writes it; a number it cannot read is left out."""
    sizes = [abs(value) for value in used]
    text = _without_roundings(fold_evidence(question))
    left: list[str] = []
    for token in number_tokens(text):
        start, end = token.span()
        if item_number(text, start, end) or _inside_a_name(text, start):
            continue
        number = parse_number(token.group())
        if number is None or not _read(abs(number), sizes):
            left.append(token.group())
    return tuple(left)


def _without_roundings(text: str) -> str:
    """``text`` with each precision it asks blanked, its other spans where they were."""
    for _ in range(_MOST_ROUNDINGS):
        _, _, span = asked_rounding(text)
        if span is None or not text[span[0] : span[1]].strip():
            break
        text = text[: span[0]] + " " * (span[1] - span[0]) + text[span[1] :]
    return text


def _inside_a_name(text: str, start: int) -> bool:
    """A digit written onto a letter: a formula's count (H2O), a symbol's index (v0, t_1)."""
    before = text[start - 1 : start]
    return bool(before) and (before.isalpha() or before == "_")


def _read(number: float, used: list[float]) -> bool:
    if any(math.isclose(number, value, rel_tol=1e-9, abs_tol=1e-12) for value in used):
        return True
    # Only an angle is excused by its stated ratio; a stated ratio is a value of its own.
    return any(_trig_pair(number, value) for value in used)


def _trig_pair(angle: float, ratio: float) -> bool:
    """``ratio`` is the sine, cosine or tangent of ``angle`` degrees, as a question rounds it."""
    if not 0 < angle < 90 or ratio <= 0:
        return False
    radians = math.radians(angle)
    return any(
        math.isclose(ratio, exact, rel_tol=_TRIG_SLACK)
        for exact in (math.sin(radians), math.cos(radians), math.tan(radians))
    )
