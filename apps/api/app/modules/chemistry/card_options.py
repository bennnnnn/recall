"""The option of a practice card that says a chemistry solve's answer: a balanced equation's
coefficients, or a limiting reagent with its yield.

"Balance Al + O₂ → Al₂O₃. What are the coefficients from left to right?" over the options
"3, 2, 4", "2, 2, 2", "1, 1, 1" and "4, 3, 2": the app balanced it (4 Al + 3 O2 -> 2 Al2O3),
but an option of several bare numbers is no value it compares (``chat.quiz_values``), so the
learner's right D was graded by a model alone, "Not quite — … so option D is correct"
(kebede#21, round-2 live chat, 2026-12-05).

So, for a balance the app solved, an option that is only the whole numbers, one per species,
left to right, is read as those coefficients; the one equal to the balance's is the right one.
Only a question that asks for them from left to right is read.

A limiting-reagent card's options name a reactant and a yield, and two of them share the
yield: "O₂ is limiting; 27.0 g H₂O" and "CH₄ is limiting; 27.0 g H₂O" over 12.0 g of CH₄ in
48.0 g of O₂, keyed to the first by a card whose own working found CH₄'s 0.7477 the smaller
(live chat, 2026-12-09). The option that names the limiting reactant, and no other, with the
solve's yield is the right one; two such options make a card with two right answers.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.modules.chemistry.extractors.parsing import LEFT_OVER, names_formula
from app.modules.chemistry.input_text import read_chemistry_text
from app.services.solving import SEVERAL_HOLD, VerifiedSolveBlock

# The chemistry operation whose answer is an equation's coefficients.
_BALANCE = "balance"
# A balance asked whether an equation as written balances ("Is Al + O2 -> Al2O3 balanced?").
_CHECK = "check"
# One species of a balanced equation, its coefficient before it ("3 O2", "Al"): a formula
# opens on a capital or a bracket and holds no space.
_TERM = re.compile(r"(?:(\d+)\s*)?[A-Z(\[][^\s]*")
_ARROW = re.compile(r"\s*(?:->|→|⟶|=)\s*")
_PLUS = re.compile(r"\s+\+\s+")
# The order the coefficients are read in: the equation's, only where the question says so.
# "From right to left", "of NH3, N2 and H2" or "the ratio of O3 to O2" over "1, 3, 2" and
# "2, 3, 1" keyed the wrong one (review of #2877), so any other wording is never read.
_LEFT_TO_RIGHT = re.compile(r"\bleft[\s-]+to[\s-]+right\b", re.IGNORECASE)
_OTHER_ORDER = re.compile(
    r"\bright[\s-]+to[\s-]+left\b|\b(?:ratio|reverse|respectively)\b", re.IGNORECASE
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
    """The one option that says the solve's answer (``SEVERAL_HOLD`` for more), or None."""
    if getattr(getattr(verified, "intent", None), "chemistry_op", None) in _LIMITING:
        return _limiting_holding(verified, question, options)
    return _coefficients_holding(verified, question, options)


def _coefficients_holding(
    verified: VerifiedSolveBlock, question: str, options: Sequence[str]
) -> int | None:
    """The one option that is the balance's coefficients, or None."""
    if not _LEFT_TO_RIGHT.search(question) or _OTHER_ORDER.search(question):
        return None  # an order the question does not say, or another one: never read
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


# The operations whose answer names the limiting reagent and its yield.
_LIMITING = frozenset({"limiting_mass", "limiting_solution"})
# "Limiting reagent = CH4; 27.0 g H2O". A tie names two ("H2 and Cl2") and is never read.
_LIMITING_ANSWER = re.compile(
    r"^Limiting reagent = (?P<limiting>[^\s;]+); (?P<value>[\d.]+) (?P<unit>[A-Za-z]+)\b"
)
# A number of its own, not a formula's count: the 27.0 of "27.0 g H2O", never its 2.
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])")
# A word for the grams of a yield: "27.0 g", "27.0 grams".
_UNIT_WORDS = {"g": r"g(?:rams?)?", "mol": r"mol(?:es?)?"}
# How near an option's yield is to the solve's: the card rounds it as it likes.
_YIELD_TOLERANCE = 0.005


def _limiting_holding(
    verified: VerifiedSolveBlock, question: str, options: Sequence[str]
) -> int | None:
    # "Which reactant is in excess?": its right option names the other one (review of #2976).
    if any(LEFT_OVER.search(text) for text in (question, *options)):
        return None
    found = _LIMITING_ANSWER.match(verified.canonical_answer or "")
    reactants = tuple(getattr(getattr(verified, "intent", None), "species", None) or ())
    if found is None or len(reactants) < 2 or len(options) < 2:
        return None
    limiting, value = found.group("limiting"), float(found.group("value"))
    unit = _UNIT_WORDS.get(found.group("unit"), re.escape(found.group("unit")))
    holding = [
        index
        for index, option in enumerate(options)
        if _says_limiting(read_chemistry_text(option), limiting, reactants, (value, unit))
    ]
    if len(holding) > 1:
        return SEVERAL_HOLD
    return holding[0] if holding else None


def _says_limiting(
    option: str, limiting: str, reactants: Sequence[str], yielded: tuple[float, str]
) -> bool:
    """The option names the limiting reactant and no other, and, when it gives a number,
    the yield in its unit: "27.0 mol" or "27.0 mg" is no 27.0 g (review of #2976)."""
    if [name for name in reactants if names_formula(option, name)] != [limiting]:
        return False
    if not _NUMBER.search(option):
        return True
    value, unit = yielded
    in_unit = re.finditer(rf"(?<![\w.])(\d+(?:\.\d+)?)\s*{unit}(?![A-Za-z])", option)
    return any(
        abs(float(found.group(1)) - value) <= _YIELD_TOLERANCE * abs(value) for found in in_unit
    )
