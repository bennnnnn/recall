"""Equations to solve together, one to a row of the pad's ``\\begin{cases}`` key: the values of
their letters, or that there are none, or no end of them."""

from __future__ import annotations

import re
from typing import Any

import sympy as sp

from app.modules.math.calculator.reader import read_expression
from app.modules.math.calculator.statement import split_sides
from app.modules.math.calculator.symbols import as_keyed
from app.modules.math.calculator.worked_out import AnswerKind, CalculatorAnswer, solution_tex
from app.modules.math.solve.together import solved_together
from app.services.solving import SolveServiceError

_SYSTEM = re.compile(r"\s*\\begin\{cases\}(.*)\\end\{cases\}\s*", re.DOTALL)
_ROW_END = re.compile(r"\\\\")
# The keypad's box round a whole row.
_BOXED = re.compile(r"\{(.*)\}", re.DOTALL)
_MAX_ROWS = 3
# Past it a system of curves has more solutions than the page's line holds.
_MAX_DEGREE = 2
_SAID: dict[str, AnswerKind] = {
    "none": "no_solution",
    "none_real": "no_real_solution",
    "infinite": "infinite",
}


def is_system(draft: str) -> bool:
    return r"\begin" in draft


def system(draft: str) -> CalculatorAnswer | None:
    """The answer to a system, or None for one that is not whole or not polynomial."""
    cases = _SYSTEM.fullmatch(draft)
    if cases is None:
        return None
    rows = [_unboxed(as_keyed(row).strip()) for row in _ROW_END.split(cases[1])]
    if not 2 <= len(rows) <= _MAX_ROWS:
        return None
    if rows[-1].count("=") == 2:  # ``x-y=1=``: the = key, pressed with the caret in the row
        rows[-1] = rows[-1].removesuffix("=").rstrip()
    equations = [_equation(row) for row in rows]
    differences = [difference for difference, _ in equations]
    unknowns = sorted(set().union(*(d.free_symbols for d in differences)), key=str)
    written = frozenset().union(*(letters for _, letters in equations))
    if not written <= {str(unknown) for unknown in unknowns}:
        return None  # a letter that cancels out (``x - x + y = 2``) can still be anything
    if not unknowns or len(unknowns) > len(rows):
        return None  # letters left over are no unknowns to give a value
    degrees = [sp.Poly(d, *unknowns).total_degree() for d in differences if not d.is_zero]
    if max(degrees) > (_MAX_DEGREE if len(unknowns) <= 2 else 1):
        return None
    # The reader's letters are real, and SymPy would drop a complex solution without a word.
    plain = {unknown: sp.Symbol(str(unknown)) for unknown in unknowns}
    pairs = [(difference.subs(plain), sp.S.Zero) for difference in differences]
    found = solved_together(pairs, list(plain.values()))
    if found.kind != "finite":
        return CalculatorAnswer(_SAID[found.kind])
    points = [[solution[letter] for letter in plain.values()] for solution in found.solutions]
    return _written(unknowns, points, decimals="." in draft)


def _unboxed(row: str) -> str:
    boxed = _BOXED.fullmatch(row)
    return boxed[1].strip() if boxed else row


def _equation(row: str) -> tuple[Any, frozenset[str]]:
    """Left side less right side, and the letters the row is written in."""
    sides, signs = split_sides(row)
    if signs != ["="]:
        raise SolveServiceError("a row of a system is one equation")
    left, right = (read_expression(side) for side in sides)
    if any(side.antiderivative or side.bare_degrees for side in (left, right)):
        raise SolveServiceError("no equation to solve with another")
    if any(needed.value.free_symbols for side in (left, right) for needed in side.needs):
        raise SolveServiceError("a letter that divides")  # ``x/x`` is no 1 at 0
    difference = sp.expand(left.value - right.value)
    if not difference.is_polynomial(*difference.free_symbols):
        raise SolveServiceError("not a polynomial equation")
    return difference, left.unknowns | right.unknowns


def _written(unknowns: list[Any], points: list[Any], *, decimals: bool) -> CalculatorAnswer:
    """``x = 2, y = 1`` for one solution; ``(x, y) = (0, 1), (1, 0)`` for several."""
    rows = [[solution_tex(value, decimals=decimals) for value in point] for point in points]
    names = [sp.latex(unknown) for unknown in unknowns]
    if len(rows) == 1:
        pairs = zip(names, rows[0], strict=True)
        return CalculatorAnswer("value", r",\quad ".join(f"{n} = {v}" for n, v in pairs))
    listed = r",\quad ".join(f"({', '.join(row)})" for row in sorted(rows, key=len))
    return CalculatorAnswer("value", f"({', '.join(names)}) = {listed}")
