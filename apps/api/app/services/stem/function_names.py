"""The function names the maths parser reads (``modules/math/solve/parse.py``), shared with
the readers that tell notation from words (chat's title check).

Every gate that decides whether a letter run is a function or an English word
reads this set, so a function the parser knows is never dropped as a word. The
lists used to drift: ``sech`` and ``\\arccot`` parsed, but a gate threw the
question away first.
"""

from __future__ import annotations

import re

TRIG = ("sin", "cos", "tan", "cot", "sec", "csc")
HYPERBOLIC = ("sinh", "cosh", "tanh", "coth", "sech", "csch")
_DIRECT = TRIG + HYPERBOLIC
# SymPy's names (``acot``) and the textbook's (``arccot``).
INVERSE = tuple(f"a{name}" for name in _DIRECT) + tuple(f"arc{name}" for name in _DIRECT)

MATH_FUNCTION_NAMES = frozenset(
    (*_DIRECT, *INVERSE, "log", "ln", "lg", "exp", "sqrt", "cbrt", "abs")
)
# The Greek letters a variable is written in, as a regex class body (``θ``, ``φ``, ``Δ``): π
# is a constant and stays out.
GREEK_LETTERS = "\u0391-\u03a9\u03b1-\u03bf\u03c1-\u03c9\u03d1\u03d5\u03f5"
# Greek letters spelled out, which the parser reads as one name each (``theta``, not t·h·e·t·a).
GREEK_NAMES = (
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota",
    "kappa", "lambda", "mu", "nu", "xi", "rho", "sigma", "tau", "upsilon", "phi",
    "chi", "psi", "omega",
)  # fmt: skip


# A function the message defines, one letter of one letter: "f(x) = x^2", "g ( t )=3t",
# "F(x) =". Never one with a letter, a digit or a mark glued before its name ("2f(x) = 6",
# "of(x)"), nor a comparison ("f(x) == 3"). Every reader of a definition asks this one
# pattern: four had drifted apart (audit, 2026-11-25).
FUNCTION_DEFINITION = re.compile(
    r"(?<!\w)(?P<name>[A-Za-z])\s*\(\s*(?P<var>[A-Za-z])\s*\)\s*=(?!=)"
)


# A function the message applies to a letter, a coefficient before its name allowed: "If
# 2f(x) = 4x + 6, find f(x)" applies f, though it defines nothing. The tool check asks this
# looser question, so SymPy never reads a model's "2*f(x)" as the product 2·f·x
# (``tool_check._applies_a_function``, 2026-11-14).
FUNCTION_APPLIED = re.compile(
    r"(?<![A-Za-z])(?P<name>[A-Za-z])\s*\(\s*(?P<var>[A-Za-z])\s*\)\s*=(?!=)"
)


def names_longest_first(names: frozenset[str] | tuple[str, ...]) -> tuple[str, ...]:
    """Longest first, so a regex or prefix match reads ``sinh`` before ``sin``."""
    return tuple(sorted(names, key=lambda name: (-len(name), name)))


def function_name_alternation(names: frozenset[str] | tuple[str, ...]) -> str:
    """``sinh|cosh|…|sin`` for a regex group."""
    return "|".join(names_longest_first(names))


_NAMES_AND_CONSTANTS = re.compile(rf"(?:{function_name_alternation(MATH_FUNCTION_NAMES)}|pi|e\^)")


def variable_letters(expr: str) -> set[str]:
    """The letters left once function names and constants go: ``sec(x) + e^x`` has x."""
    return {ch for ch in _NAMES_AND_CONSTANTS.sub("", expr) if ch.isalpha()}
