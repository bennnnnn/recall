"""Exact elimination for linear systems beyond the two-variable shortcuts."""

from __future__ import annotations

from typing import Any

from sympy import Matrix, latex, linear_eq_to_matrix

from app.modules.math.solve.declines import declines
from app.modules.math.solve.key_step import KeyStep, equation_tex, label_tex
from app.modules.math.solve.system_traces import system_check_latex
from app.modules.math.solve.traces import parse_sides, symbol_named


def _reduce(rows: Any, symbols: list[Any]) -> tuple[list[KeyStep], dict[int, int]]:
    """Keep equation numbers stable, even when the next pivot is below a zero."""
    steps: list[KeyStep] = []
    pivots: dict[int, int] = {}

    def show(index: int, label: str) -> None:
        left = sum(rows[index, j] * symbol for j, symbol in enumerate(symbols))
        steps.append(KeyStep(label, equation_tex(left, rows[index, -1])))

    for col in range(len(symbols)):
        candidates = [i for i in range(rows.rows) if i not in pivots.values() and rows[i, col]]
        if not candidates:
            continue
        pivot = min(candidates, key=lambda i: abs(rows[i, col]) != 1)
        pivots[col] = pivot
        divisor = rows[pivot, col]
        if divisor != 1:
            rows[pivot, :] = rows[pivot, :] / divisor
            show(pivot, f"Divide equation ({pivot + 1}) by {label_tex(divisor)}")
        for i in range(rows.rows):
            factor = rows[i, col]
            if i == pivot or not factor:
                continue
            rows[i, :] = rows[i, :] - factor * rows[pivot, :]
            scale = "" if abs(factor) == 1 else f"{label_tex(abs(factor))} times "
            operation = "Subtract" if factor > 0 else "Add"
            link = "from" if factor > 0 else "to"
            show(i, f"{operation} {scale}equation ({pivot + 1}) {link} equation ({i + 1})")
            if all(rows[i, j] == 0 for j in range(len(symbols))) and rows[i, -1]:
                return steps, pivots
    return steps, pivots


@declines(None)
def elimination_trace(
    equations: list[tuple[str, str]], variables: list[str], kind: str
) -> tuple[list[KeyStep], str, str] | None:
    """Only invertible row operations. Check the result against the original
    system and the solver's independent classification before teaching it."""
    sides = parse_sides([side for pair in equations for side in pair], variables)
    if not sides:
        return None
    symbols = [symbol_named(tuple(sides), name) for name in variables]
    pairs = list(zip(sides[::2], sides[1::2], strict=True))
    if any(not side.is_polynomial(*symbols) for side in sides):
        return None
    matrix, values = linear_eq_to_matrix([left - right for left, right in pairs], symbols)
    rows = matrix.row_join(values)
    if not all(value.is_Rational for value in rows):
        return None
    given = r", \quad ".join(equation_tex(*pair) for pair in pairs)
    steps, pivots = _reduce(rows, symbols)
    for i in range(rows.rows):
        if not any(rows[i, :-1]) and rows[i, -1]:
            if kind != "none" or not steps:
                return None
            return steps, given, rf"0 \ne {latex(rows[i, -1])}"
    free = [symbol for j, symbol in enumerate(symbols) if j not in pivots]
    if kind != ("infinite" if free else "finite"):
        return None
    solution = {symbol: symbol for symbol in free}
    for j, i in pivots.items():
        symbol = symbols[j]
        value = rows[i, -1] - (rows[i, :-1] * Matrix(symbols))[0] + symbol
        solution[symbol] = value
        if value.free_symbols:
            steps.append(KeyStep(f"Isolate {symbol}", equation_tex(symbol, value)))
    if free:
        steps.append(
            KeyStep(
                "The free variables can take any value"
                if len(free) > 1
                else "The free variable can take any value",
                ", ".join(latex(v) for v in free) + r" \in \mathbb{R}",
            )
        )
    check = system_check_latex(pairs, variables, solution)
    return (steps, given, check) if steps and check else None
