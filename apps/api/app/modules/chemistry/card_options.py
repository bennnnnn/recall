"""The option of a practice card that gives a balanced equation's coefficients.

"Balance Al + O₂ → Al₂O₃. What are the coefficients from left to right?" over the options
"3, 2, 4", "2, 2, 2", "1, 1, 1" and "4, 3, 2": the app balanced it (4 Al + 3 O2 -> 2 Al2O3),
but an option of several bare numbers is no value it compares (``chat.quiz_values``), so the
learner's right D was graded by a model alone, "Not quite — … so option D is correct"
(kebede#21, round-2 live chat, 2026-12-05).

So, for a balance the app solved, an option that is only the whole numbers, one per species,
left to right, is read as those coefficients; the one equal to the balance's is the right one.
A question that asks for them in another order, or names its own, is never read.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.services.solving import VerifiedSolveBlock

# The chemistry operation whose answer is an equation's coefficients.
_BALANCE = "balance"
# A balance asked whether an equation as written balances ("Is Al + O2 -> Al2O3 balanced?").
_CHECK = "check"
# One species of a balanced equation, its coefficient before it ("3 O2", "Al"): a formula
# opens on a capital or a bracket and holds no space.
_TERM = re.compile(r"(?:(\d+)\s*)?[A-Z(\[][^\s]*")
_ARROW = re.compile(r"\s*(?:->|→|⟶|=)\s*")
_PLUS = re.compile(r"\s+\+\s+")
# The order the coefficients are read in, as the equation writes them; any other order, or
# a list of species of the question's own, is never read here ("give the coefficients from
# right to left" over "1, 3, 2" and "2, 3, 1" keyed the wrong one, review of #2877).
_LEFT_TO_RIGHT = re.compile(r"\b(?:from\s+)?left\s+to\s+right\b", re.IGNORECASE)
_OTHER_ORDER = re.compile(
    r"\b(?:order|right\s+to\s+left|first|last|reverse|respectively|of\s+each)\b", re.IGNORECASE
)
# An option of bare whole numbers: "4, 3, 2", "4:3:2", "4 3 2".
_COEFFICIENTS = re.compile(r"^\s*\d+(?:\s*[,:;]\s*\d+|\s+\d+)+\s*\.?\s*$")


def _coefficients(equation: str) -> tuple[int, ...] | None:
    """Each species' coefficient, left to right, 1 when none is written."""
    sides = _ARROW.split(equation.strip())
    if len(sides) != 2:
        return None
    found: list[int] = []
    for side in sides:
        for term in _PLUS.split(side.strip()):
            match = _TERM.fullmatch(term)
            if match is None:
                return None
            found.append(int(match.group(1)) if match.group(1) else 1)
    return tuple(found)


def option_holding(
    verified: VerifiedSolveBlock, question: str, options: Sequence[str]
) -> int | None:
    """The module's rule: the one option that is the balance's coefficients, or None."""
    if _OTHER_ORDER.search(_LEFT_TO_RIGHT.sub(" ", question)):
        return None  # "from right to left", "products first": an order this never reads
    intent = getattr(verified, "intent", None)
    if getattr(intent, "chemistry_op", None) != _BALANCE or not verified.canonical_answer:
        return None
    if getattr(intent, "target", None) == _CHECK:
        return None  # its answer is a sentence on whether the equation balances
    balanced = _coefficients(verified.canonical_answer)
    if balanced is None or len(options) < 2:
        return None
    if not all(_COEFFICIENTS.match(option) for option in options):
        return None
    read = [tuple(int(n) for n in re.findall(r"\d+", option)) for option in options]
    holding = [index for index, numbers in enumerate(read) if numbers == balanced]
    return holding[0] if len(holding) == 1 else None
