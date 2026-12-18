"""Build display rows from the same checked algebra used for the answer."""

from collections.abc import Sequence
from typing import Any

from app.services.formal.answer import FormalValue, FormalWorking, unit_latex
from app.services.formal.maths import Setup
from app.services.formal.money import currency_mark, money_latex
from app.services.formal.problem import FormalProblem
from app.services.stem.rounding_rule import Precision, number_latex

# A value the working carries, to six figures as a solver's working ends ("t = 4.82488 s",
# owner, 2026-11-23): eight printed float noise ("θ = 0.87266463 rad", 2026-12-17).
_WORKING_PRECISION = Precision(figures=6)


def _value(value: float, unit: str) -> str:
    mark = currency_mark(unit)
    if mark is not None:
        return money_latex(value, mark)
    number = number_latex(value, _WORKING_PRECISION, pad=False)
    shown_unit = unit_latex(unit)
    return f"{number}\\, {shown_unit}" if shown_unit else number


def _equates(symbol: str, value: str) -> str:
    return f"{symbol} {value}" if value.startswith(r"\approx ") else f"{symbol} = {value}"


def _given_row(setup: Setup, symbol: Any, written_unit: str) -> str:
    from sympy import latex

    row = _equates(latex(symbol), _value(setup.written[symbol], written_unit))
    if setup.written_units[symbol] != setup.units[symbol]:
        row += f" = {_value(setup.values[symbol], format(setup.units[symbol], '~'))}"
    return row


def solved_working(
    setup: Setup,
    problem: FormalProblem,
    solutions: list[dict[Any, Any]],
    answers: Sequence[FormalValue],
) -> FormalWorking | None:
    """Render all requested targets from one complete, unambiguous solution."""
    from sympy import latex

    if len(solutions) != 1:
        return None
    solved = solutions[0]
    targets = {setup.symbols[answer.symbol] for answer in answers}
    intermediate_symbols = [
        symbol for symbol in setup.unknowns if symbol in solved and symbol not in targets
    ]
    givens = tuple(
        _given_row(setup, setup.symbols[given.symbol], given.unit) for given in problem.givens
    )
    equations = tuple(f"{latex(lhs)} = {latex(rhs)}" for lhs, rhs in setup.equations)
    numeric = setup.values
    substituted = tuple(
        f"{latex(lhs.subs(numeric))} = {latex(rhs.subs(numeric))}" for lhs, rhs in setup.equations
    )
    currency_units = {u.symbol: u.unit for u in problem.unknowns if currency_mark(u.unit)}
    try:
        intermediate = tuple(
            _equates(
                latex(symbol),
                _value(
                    float(solved[symbol]),
                    currency_units.get(str(symbol), format(setup.units[symbol], "~")),
                ),
            )
            for symbol in intermediate_symbols
        )
    except (TypeError, ValueError, OverflowError):
        return None
    return FormalWorking(
        r"\quad ".join(
            rf"\text{{({answer.part})}}\ {latex(setup.symbols[answer.symbol])}"
            if answer.part
            else latex(setup.symbols[answer.symbol])
            for answer in answers
        ),
        givens,
        equations,
        (
            *dict.fromkeys(substituted),
            *intermediate,
            *(
                _equates(
                    latex(setup.symbols[answer.symbol]),
                    _value(answer.value, answer.unit) + answer.axis_latex,
                )
                for answer in answers
            ),
        ),
    )
