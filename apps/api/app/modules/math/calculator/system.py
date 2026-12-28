"""Equations to solve together, one to a row of the pad's ``\\begin{cases}`` key: the values of
their letters, or that there are none, or no end of them."""

from __future__ import annotations

import re
from typing import Any

import sympy as sp

from app.modules.math.calculator.reader import read_expression
from app.modules.math.calculator.statement import split_sides
from app.modules.math.calculator.symbols import as_keyed
from app.modules.math.calculator.worked_out import CalculatorAnswer, solution_tex
from app.services.solving import SolveServiceError

_SYSTEM = re.compile(r"\s*\\begin\{cases\}(.*)\\end\{cases\}\s*", re.DOTALL)
_ROW_END = re.compile(r"\\\\")
# The keypad's box round a whole row.
_BOXED = re.compile(r"\{(.*)\}", re.DOTALL)
_MAX_ROWS = 3
# Past it a system of curves has more solutions than the page's line holds, or none SymPy proves.
_MAX_DEGREE = 2
_MAX_OPERATIONS = 40


def is_system(draft: str) -> bool:
    return r"\begin" in draft


def system(draft: str) -> CalculatorAnswer | None:
    """The answer to a system, or None for one that is not whole or not polynomial."""
    found = _SYSTEM.fullmatch(draft)
    if found is None:
        return None
    rows = [_unboxed(as_keyed(row).strip()) for row in _ROW_END.split(found[1])]
    if not 2 <= len(rows) <= _MAX_ROWS:
        return None
    equations = [_equation(row) for row in rows]
    differences = [difference for difference, _ in equations]
    unknowns = sorted(set().union(*(d.free_symbols for d in differences)), key=str)
    written = frozenset().union(*(letters for _, letters in equations))
    if not written <= {str(unknown) for unknown in unknowns}:
        return None  # a letter that cancels out (``x - x + y = 2``) can still be anything
    if not unknowns or len(unknowns) > len(rows):
        return None  # letters left over are no unknowns to give a value
    degrees = [sp.Poly(d, *unknowns).total_degree() for d in differences if not d.is_zero]
    if max(degrees) <= 1:
        return _lines(differences, unknowns, decimals="." in draft)
    if max(degrees) > _MAX_DEGREE or len(unknowns) > 2:
        return None
    return _curves(differences, unknowns, decimals="." in draft)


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


def _lines(differences: list[Any], unknowns: list[Any], *, decimals: bool) -> CalculatorAnswer:
    solutions = sp.linsolve(differences, *unknowns)
    if solutions is sp.S.EmptySet:
        return CalculatorAnswer("no_solution")
    (values,) = solutions
    if any(value.free_symbols for value in values):
        return CalculatorAnswer("infinite")
    return _written(unknowns, [values], differences, decimals=decimals)


def _curves(
    differences: list[Any], unknowns: list[Any], *, decimals: bool
) -> CalculatorAnswer | None:
    if sp.groebner(differences, *unknowns).exprs == [1]:
        return CalculatorAnswer("no_solution")
    # The reader's letters are real, and SymPy would drop a complex solution without a word.
    plain = {unknown: sp.Symbol(str(unknown)) for unknown in unknowns}
    differences = [difference.subs(plain) for difference in differences]
    unknowns = list(plain.values())
    found = sp.solve(differences, unknowns, dict=True)
    points = [tuple(solution.get(unknown) for unknown in unknowns) for solution in found]
    if not points or any(value is None or value.free_symbols for p in points for value in p):
        return None  # a curve in common, or none found and none ruled out
    if any(value.count_ops() > _MAX_OPERATIONS for point in points for value in point):
        return None  # roots of roots: too long to show, and many seconds to check
    real = [point for point in points if all(_is_real(value) for value in point)]
    if not real:
        return CalculatorAnswer("no_real_solution")
    return _written(unknowns, real, differences, decimals=decimals)


def _is_real(value: Any) -> bool:
    """SymPy leaves ``5/2 - sqrt(23) i / 2`` undecided until its imaginary part is taken out."""
    imaginary = sp.simplify(sp.im(sp.expand_complex(value)))
    if imaginary.is_zero is None:
        raise SolveServiceError("not known to be real")
    return bool(imaginary.is_zero)


def _written(
    unknowns: list[Any], points: list[Any], differences: list[Any], *, decimals: bool
) -> CalculatorAnswer:
    """``x = 2, y = 1`` for one solution; ``(x, y) = (0, 1), (1, 0)`` for several."""
    for point in points:
        at = dict(zip(unknowns, point, strict=True))
        if any(sp.simplify(d.subs(at)) != 0 for d in differences):
            raise SolveServiceError("a solution that does not fit the equations")
    rows = [[solution_tex(value, decimals=decimals) for value in point] for point in points]
    names = [sp.latex(unknown) for unknown in unknowns]
    if len(rows) == 1:
        pairs = zip(names, rows[0], strict=True)
        return CalculatorAnswer("value", r",\quad ".join(f"{n} = {v}" for n, v in pairs))
    listed = r",\quad ".join(f"({', '.join(row)})" for row in sorted(rows, key=len))
    return CalculatorAnswer("value", f"({', '.join(names)}) = {listed}")
