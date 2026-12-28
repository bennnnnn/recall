"""Systems of equations solved by SymPy, with a dependent system read as infinitely many
solutions and an inconsistent one as none."""

from __future__ import annotations

from typing import Any

from sympy import Pow, Symbol, latex, nan, simplify, zoo

from app.modules.math.schemas import MathSystemSolveResult, SystemOfEquationsInput
from app.modules.math.solve.display import in_decimals
from app.modules.math.solve.equations import _reject_high_degree
from app.modules.math.solve.parse import SolveServiceError, parse_expression
from app.modules.math.solve.solved_functions import reject_unsolved_functions
from app.modules.math.solve.together import solved_together

_NOTHING_TO_LIST = {
    "none": "No solution — the equations are inconsistent.",
    "none_real": "No real solution.",
    "infinite": "Infinitely many solutions (every equation is an identity).",
}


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


def _refuse_undefined(sides: list[tuple[Any, list[Any]]], solutions: list[dict[Any, Any]]) -> None:
    """Raise where a side as written has no value at a solution: SymPy reads ``x/x`` as 1, and
    ``x/x + y = 1`` with ``x - y = 0`` got x = 0."""
    for written, under in sides:
        if any(
            written.subs(solution).has(nan, zoo)
            or any(simplify(base.subs(solution)).is_zero for base in under)
            for solution in solutions
        ):
            raise SolveServiceError("A solution the equations are not defined at")


def solve_system(data: SystemOfEquationsInput) -> MathSystemSolveResult:
    syms = [Symbol(v) for v in data.variables]
    parsed_pairs: list[tuple[Any, Any]] = []
    step_lines: list[str] = []
    for i, (lhs_raw, rhs_raw) in enumerate(data.equations, start=1):
        lhs = parse_expression(lhs_raw, data.variables)
        rhs = parse_expression(rhs_raw, data.variables)
        reject_unsolved_functions((lhs_raw, rhs_raw), (lhs, rhs), data.variables)
        _reject_high_degree(lhs, rhs, data.variables)
        parsed_pairs.append((lhs, rhs))
        step_lines.append(f"Equation {i}: {latex(lhs)} = {latex(rhs)}")

    written = _written_sides(data)
    found = solved_together(
        parsed_pairs,
        syms,
        written=tuple(side for side, _ in written),
        complex_solutions=data.complex_solutions,
    )
    if found.kind == "infinite" and found.solutions:
        if any(base.free_symbols for _, under in written for base in under):
            raise SolveServiceError("A letter it divides by may be 0 somewhere along the solutions")
    elif found.kind == "finite":
        _refuse_undefined(written, found.solutions)
    decimals = any("." in side for pair in data.equations for side in pair)
    solutions = [
        {str(sym): latex(in_decimals(v) if decimals else v) for sym, v in solution.items()}
        for solution in found.solutions
    ]
    said = "Infinitely many solutions" if found.kind == "infinite" else "Solution"
    step_lines.extend(
        f"{said}: {', '.join(f'{name} = {value}' for name, value in solution.items())}"
        for solution in solutions
    )
    if not solutions:
        step_lines.append(_NOTHING_TO_LIST[found.kind])
    return MathSystemSolveResult(solutions=solutions, steps=step_lines, solution_kind=found.kind)
