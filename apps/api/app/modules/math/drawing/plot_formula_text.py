"""Read formula text, preserving unevaluated expressions and separating trailing units."""

from __future__ import annotations

import re
from typing import Any

from sympy import Expr

from app.modules.math.function_names import GREEK_NAMES, MATH_FUNCTION_NAMES
from app.modules.math.solve.parse import parse_expression
from app.services.solving import SolveServiceError

# The one-letter units a formula is written with ("(9 - x/2) N", "(3t + 2) m"). Not C, the
# constant of an antiderivative ("y = (x + 1) C"); the unit registry's other letters (c, e,
# k, F, R, ...) are constants a question writes too, so it is no list of them.
_LETTER_UNITS = frozenset({"m", "s", "g", "N", "J", "W", "V", "A", "K", "\u03a9"})
# A unit's power or rate ("s^-1", "m/s"): a unit, never the letter a question gives a value.
_POWER_OR_RATE = re.compile(r"/|\^|\*\*|[\u00b2\u00b3]")
# The words a formula is written with, the parser's own function names: any other word of
# three letters or more is prose, and ends it ("F = (9 - x/2) N moves a body ...").
_MATH_WORDS = MATH_FUNCTION_NAMES | frozenset(GREEK_NAMES) | {"pi", "max", "min", "sgn"}


def maths_word(word: str) -> bool:
    """A function name, or one glued to its argument's letters as the parser reads it
    ("sinx", "cosx", "lnx", "sinht"); "since" is prose."""
    return word in _MATH_WORDS or any(
        word.startswith(name) and _an_argument(word[len(name) :]) for name in MATH_FUNCTION_NAMES
    )


def _an_argument(glued: str) -> bool:
    """What a function name is glued to: one letter or π ("sinx", "cospi"); "since" is
    prose."""
    return len(glued) == 1 or glued == "pi"


# A letter the text gives a value ("where m = 3"): a factor, never a unit.
GIVEN = re.compile(r"(?<![A-Za-z])([A-Za-z])\s*=\s*[-+]?\d")


def without_unit(formula: str, given: frozenset[str] = frozenset()) -> str:
    """ "t² - 4t + 3 m/s" without its unit: the last word (or two, "m s") when it is a unit,
    never a letter the text gives a value (``given``: "y = (x + 1) m, where m = 3") unless
    written as a unit's power or rate ("m s^-1" beside "s = 0"). After a number: letters
    and a slash, or two or more letters. After a bracket or the formula's variable ("x =
    t^2 - 4t m"): those, or a one-letter unit (``_LETTER_UNITS``); and never a letter the
    formula is written in ("(x + 1) x"). Another lone letter is a factor ("(x + 1) k",
    "(x + 1) C")."""
    for _ in range(2):
        head, _, last = formula.rpartition(" ")
        head = head.rstrip()
        bare = re.sub(r"(?:\^|\*\*)?\(?-?[0-9\u00b2\u00b3]+\)?", "", last.replace("/", ""))
        given_value = bare in given and _POWER_OR_RATE.search(last) is None
        if not head or not bare.isalpha() or given_value or bare.lower() in _MATH_WORDS:
            return formula  # "2 pi" and "(x + 1) pi" end in a constant, not a unit
        if head.rsplit(" ", 1)[-1].lower() in _MATH_WORDS:
            return formula  # "2 sin s": the last word is the function's argument
        if head[-1:].isdigit() and (len(bare) > 1 or "/" in last):
            formula = head
            continue
        unit_like = len(bare) > 1 or "/" in last or bare in _LETTER_UNITS
        written_in = re.search(rf"(?<![A-Za-z]){re.escape(bare)}(?![A-Za-z])", head)
        after = head[-1:] == ")" or head[-1:].isalpha()
        if not (after and unit_like and not written_in):
            return formula
        formula = head
    return formula


def as_written(formula: str, parsed: Any) -> Any | None:
    """``formula`` read as it is written, SymPy's simplifications left undone."""
    letters = sorted(str(symbol) for symbol in parsed.free_symbols)
    try:
        raw = parse_expression(formula, letters, evaluate=False)
    except (SolveServiceError, SyntaxError, TypeError, ValueError, AttributeError):
        return None
    return raw if isinstance(raw, Expr) else None
