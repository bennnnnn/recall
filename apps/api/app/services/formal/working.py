"""Build display rows from the same checked algebra used for the answer."""

from collections.abc import Sequence
from math import isclose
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
    # A conversion is shown only when it changes the number (10 cm = 0.1 m, 20 °C = 293.15 K):
    # a unit named again in base units, the same number ("900 Hz = 900 1/s", "5 N = 5 kg m/s²"),
    # teaches nothing (live physics round, 2026-12-18).
    if setup.written_units[symbol] != setup.units[symbol] and not isclose(
        setup.written[symbol], setup.values[symbol], rel_tol=1e-12, abs_tol=0.0
    ):
        row += f" = {_value(setup.values[symbol], format(setup.units[symbol], '~'))}"
    return row


def _number(value: float) -> str:
    """A value as the substitution row writes it; a negative one in brackets."""
    shown = number_latex(value, _WORKING_PRECISION, pad=False)
    return rf"\left({shown}\right)" if value < 0 else shown


def _side(expr: Any, names: dict[Any, str]) -> str:
    """``expr`` printed with each named symbol written as its value, the formula's own shape
    kept: ``subs`` works it out on the way in (p_0 (r + 1) came out 46.0, not 40 (0.15 + 1))."""
    from sympy import latex

    return latex(expr, symbol_names=names, mul_symbol="times") if names else latex(expr)


def _worked_part(part: Any, numeric: dict[Any, float]) -> str:
    value = float(part.subs(numeric))
    return _number(value)


def _middle(rhs: Any, numeric: dict[Any, float]) -> str | None:
    """The right side with each part of its top operation worked out, in the order the formula
    prints: a fraction as its top over its bottom, a sum term by term, a product factor by
    factor, a root of its worked radicand. None when there is no such step to show."""
    from sympy import fraction

    top, bottom = fraction(rhs, exact=True)
    if bottom != 1:
        return rf"\frac{{{_worked_part(top, numeric)}}}{{{_worked_part(bottom, numeric)}}}"
    if rhs.is_Add:
        shown = ""
        for term in rhs.as_ordered_terms():
            value = float(term.subs(numeric))
            number = number_latex(abs(value), _WORKING_PRECISION, pad=False)
            sign = "-" if value < 0 else "+"
            shown = (
                f"-{number}"
                if not shown and value < 0
                else (number if not shown else f"{shown} {sign} {number}")
            )
        return shown
    if rhs.is_Mul:
        # A negative coefficient is the sign of the product (-200 by 0.2), never a factor of -1.
        coefficient, rest = rhs.as_coeff_Mul()
        factors = [abs(coefficient)] if abs(coefficient) != 1 else []
        factors.extend(rest.as_ordered_factors())
        shown = r" \times ".join(_worked_part(factor, numeric) for factor in factors)
        return f"-{shown}" if coefficient < 0 else shown
    if rhs.is_Pow and rhs.exp.is_Rational and rhs.exp.p == 1 and rhs.exp.q > 1:
        index = "" if rhs.exp.q == 2 else f"[{rhs.exp.q}]"
        return rf"\sqrt{index}{{{_worked_part(rhs.base, numeric)}}}"
    if rhs.is_Pow:
        return f"{{{_worked_part(rhs.base, numeric)}}}^{{{_worked_part(rhs.exp, numeric)}}}"
    return None


def _written_names(setup: Setup) -> dict[Any, str]:
    """Each given as the substitution row writes it: in base SI, except an angle written in
    degrees, which stays in degrees (cos(30°), never cos(0.52359878), which a calculator in
    degree mode misreads)."""
    names = {symbol: _number(float(value)) for symbol, value in setup.values.items()}
    for symbol, unit in setup.written_units.items():
        if symbol in setup.written and str(unit) == "degree":
            names[symbol] = rf"{_number(float(setup.written[symbol]))}^{{\circ}}"
    return names


def _plugged_rows(
    lhs: Any, rhs: Any, numeric: dict[Any, float], names: dict[Any, str]
) -> tuple[str, ...]:
    """The equation with the givens written in, then, when every value of the right side is
    known and a part of it is more than one number, its top operation over each part worked
    out (40 (0.15 + 1), then 40 by 1.15): the rows between a formula and its result, so no
    working jumps from one to the other (a 15% rise showed p_1 = p_0 (r + 1), then 46.0)."""
    left = _side(lhs, names)
    plugged = f"{left} = {_side(rhs, names)}"
    known = numeric.keys()
    if not rhs.args or not rhs.free_symbols or not rhs.free_symbols <= known:
        return (plugged,)
    if all(arg.is_Atom for arg in rhs.args):
        return (plugged,)
    if any(r"^{\circ}" in names.get(symbol, "") for symbol in rhs.free_symbols):
        # The parts are worked out in radians, which a row of degrees cannot show.
        return (plugged,)
    try:
        middle = _middle(rhs, numeric)
    except (TypeError, ValueError):
        return (plugged,)
    return (plugged,) if middle is None else (plugged, f"{left} = {middle}")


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
        row
        for lhs, rhs in setup.equations
        for row in _plugged_rows(lhs, rhs, numeric, _written_names(setup))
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
