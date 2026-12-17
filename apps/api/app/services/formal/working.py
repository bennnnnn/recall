"""Build display rows from the same checked algebra used for the answer."""

from typing import Any

from app.services.formal.answer import FormalValue, FormalWorking, unit_latex
from app.services.formal.maths import Setup
from app.services.formal.problem import FormalProblem
from app.services.stem.rounding_rule import Precision, number_latex

_WORKING_PRECISION = Precision(figures=8)


def _value(value: float, unit: str) -> str:
    number = number_latex(value, _WORKING_PRECISION, pad=False)
    shown_unit = unit_latex(unit)
    return f"{number}\\, {shown_unit}" if shown_unit else number


def _given_row(setup: Setup, symbol: Any, written_unit: str) -> str:
    from sympy import latex

    row = f"{latex(symbol)} = {_value(setup.written[symbol], written_unit)}"
    if setup.written_units[symbol] != setup.units[symbol]:
        row += f" = {_value(setup.values[symbol], format(setup.units[symbol], '~'))}"
    return row


def solved_working(
    setup: Setup, problem: FormalProblem, solutions: list[dict[Any, Any]], answer: FormalValue
) -> FormalWorking | None:
    """Render a single target only when the full solution is unambiguous."""
    from sympy import latex

    if len(solutions) != 1:
        return None
    solved = solutions[0]
    target = setup.symbols[answer.symbol]
    symbols = [symbol for symbol in setup.unknowns if symbol in solved and symbol != target]
    givens = tuple(
        _given_row(setup, setup.symbols[given.symbol], given.unit) for given in problem.givens
    )
    equations = tuple(f"{latex(lhs)} = {latex(rhs)}" for lhs, rhs in setup.equations)
    numeric = setup.values
    substituted = tuple(
        f"{latex(lhs.subs(numeric))} = {latex(rhs.subs(numeric))}" for lhs, rhs in setup.equations
    )
    try:
        intermediate = tuple(
            f"{latex(symbol)} = {_value(float(solved[symbol]), format(setup.units[symbol], '~'))}"
            for symbol in symbols
        )
    except (TypeError, ValueError, OverflowError):
        return None
    return FormalWorking(
        latex(target),
        givens,
        equations,
        (
            *dict.fromkeys(substituted),
            *intermediate,
            f"{latex(target)} = {_value(answer.value, answer.unit)}",
        ),
    )
