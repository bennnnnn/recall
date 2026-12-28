"""Systems of equations solved by SymPy, with a dependent system read as infinitely many
solutions and an inconsistent one as none."""

from __future__ import annotations

from typing import Any, Literal

from sympy import Eq, Poly, Pow, S, Symbol, latex, nan, simplify, solve, solveset, zoo

from app.modules.math.schemas import MathSystemSolveResult, SystemOfEquationsInput
from app.modules.math.solve.equations import _reject_high_degree, known_realness
from app.modules.math.solve.holds import bends, holds_over_a_stretch
from app.modules.math.solve.parse import SolveServiceError, parse_expression
from app.modules.math.solve.solved_functions import reject_unsolved_functions


def _classify_system_no_solution(pairs: list[tuple[Any, Any]]) -> Literal["none", "infinite"]:
    """Mirrors _classify_no_solution for the system case: solve() returning
    [] for every equation independently being a tautology (e.g. "x = x" AND
    "y = y") means infinitely many solutions; anything else is "none"
    ``_refuse_unproven`` has first refused a system ``solve()`` only failed on. A genuinely
    underdetermined-but-non-trivial system (e.g. "x + y = 5" and
    "2x + 2y = 10") is NOT handled here — solve() already returns a
    parametrized solution for that case instead of an empty list, so it's
    caught by the free-symbol check in solve_system instead."""
    if all(simplify(lhs - rhs).is_zero for lhs, rhs in pairs):
        return "infinite"
    return "none"


def _refuse_unproven(pairs: list[tuple[Any, Any]], variables: list[str]) -> None:
    """Raise where ``solve()`` found nothing though one of the equations holds over a stretch:
    ``sqrt(x^2) = x`` with ``y = 2`` is true for every x >= 0, and got "no solution"."""
    for lhs, rhs in pairs:
        difference = simplify(lhs - rhs)
        letters = {str(symbol) for symbol in difference.free_symbols}
        if letters and letters.isdisjoint(variables):
            # ``a x = a x + a`` holds for every x where a = 0.
            raise SolveServiceError("Whether it holds depends on another letter")
        if difference.is_zero or not bends(difference):
            continue
        if any(
            holds_over_a_stretch(difference, name) is not False
            for name in variables
            if Symbol(name) in difference.free_symbols
        ):
            raise SolveServiceError("True for some values, which no solution was found for")
        unknowns = [s for s in difference.free_symbols if str(s) in variables]
        # ``sqrt(x^2) = x + y`` holds over a stretch at y = 0 alone.
        if len(unknowns) > 1 or solveset(difference, unknowns[0], S.Reals) is not S.EmptySet:
            raise SolveServiceError("No solution was found, nor proven not to be there")


def _written_sides(data: SystemOfEquationsInput) -> list[tuple[Any, list[Any]]]:
    """Each side as written, nothing cancelled, with what it divides by."""
    sides = [
        parse_expression(side, data.variables, evaluate=False)
        for pair in data.equations
        for side in pair
    ]
    return [
        (side, [power.base for power in side.atoms(Pow) if power.exp.is_negative]) for side in sides
    ]


def _refuse_undefined(data: SystemOfEquationsInput, solutions: list[dict[Any, Any]]) -> None:
    """Raise where a side as written has no value at a solution: SymPy reads ``x/x`` as 1, and
    ``x/x + y = 1`` with ``x - y = 0`` got x = 0."""
    for written, under in _written_sides(data):
        if any(
            written.subs(solution).has(nan, zoo)
            or any(simplify(base.subs(solution)).is_zero for base in under)
            for solution in solutions
        ):
            raise SolveServiceError("A solution the equations are not defined at")


def _is_complex(solution: dict[Any, Any]) -> bool:
    return any(
        not value.free_symbols and known_realness(value) is False for value in solution.values()
    )


def _is_real_family(value: Any) -> bool:
    """Real at every value of the letters left free. ``x^2+y^2=0`` written twice is
    ``x = ±iy``, real only at 0, and was given infinitely many solutions."""
    letters = sorted(value.free_symbols, key=str)
    if not letters:
        return known_realness(value) is True
    return bool(value.is_polynomial(*letters)) and all(
        known_realness(number) is True for number in Poly(value, *letters).coeffs()
    )


def solve_system(data: SystemOfEquationsInput) -> MathSystemSolveResult:
    syms = [Symbol(v) for v in data.variables]
    equations = []
    parsed_pairs: list[tuple[Any, Any]] = []
    step_lines: list[str] = []
    for i, (lhs_raw, rhs_raw) in enumerate(data.equations, start=1):
        lhs = parse_expression(lhs_raw, data.variables)
        rhs = parse_expression(rhs_raw, data.variables)
        reject_unsolved_functions((lhs_raw, rhs_raw), (lhs, rhs), data.variables)
        _reject_high_degree(lhs, rhs, data.variables)
        equations.append(Eq(lhs, rhs))
        parsed_pairs.append((lhs, rhs))
        step_lines.append(f"Equation {i}: {latex(lhs)} = {latex(rhs)}")

    try:
        raw_solutions = solve(equations, syms, dict=True)
    except Exception as exc:
        raise SolveServiceError("Could not solve system of equations") from exc

    # School algebra is over the reals: a curve and a line that never meet have no real
    # solution, not two complex ones, unless the request asks for those.
    real = [sol for sol in raw_solutions if data.complex_solutions or not _is_complex(sol)]
    none_real = bool(raw_solutions) and not real
    raw_solutions = real
    solutions: list[dict[str, str]] = [
        {str(sym): latex(val) for sym, val in sol.items()} for sol in raw_solutions
    ]

    # solve() returns a non-empty (but parametrized) solution for a
    # dependent/underdetermined system rather than an empty list — a value
    # that still contains one of the OTHER declared unknowns as a free
    # symbol means the system has infinitely many solutions, not a single
    # finite one, even though `solutions` isn't empty.
    declared = set(syms)
    is_parametrized = any(
        any(sympy_val.free_symbols & declared for sympy_val in sol.values())
        for sol in raw_solutions
    )

    solution_kind: Literal["finite", "none", "none_real", "infinite"] = "finite"
    if none_real:
        solution_kind = "none_real"
        step_lines.append("No real solution.")
    elif is_parametrized:
        if any(base.free_symbols for _, under in _written_sides(data) for base in under):
            raise SolveServiceError("A letter it divides by may be 0 somewhere along the solutions")
        if not data.complex_solutions and not all(
            _is_real_family(value) for sol in raw_solutions for value in sol.values()
        ):
            raise SolveServiceError("Solutions that may not be real")
        solution_kind = "infinite"
        for sol in solutions:
            parts = ", ".join(f"{k} = {v}" for k, v in sol.items())
            step_lines.append(f"Infinitely many solutions (one free variable): {parts}")
    elif solutions:
        _refuse_undefined(data, raw_solutions)
        for sol in solutions:
            parts = ", ".join(f"{k} = {v}" for k, v in sol.items())
            step_lines.append(f"Solution: {parts}")
    else:
        _refuse_unproven(parsed_pairs, data.variables)
        solution_kind = _classify_system_no_solution(parsed_pairs)
        if solution_kind == "infinite":
            step_lines.append("Infinitely many solutions (every equation is an identity).")
        else:
            step_lines.append("No solution — the equations are inconsistent.")

    return MathSystemSolveResult(solutions=solutions, steps=step_lines, solution_kind=solution_kind)
