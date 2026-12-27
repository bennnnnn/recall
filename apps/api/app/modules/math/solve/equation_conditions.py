"""The conditions a solved equation states: ``x \\ne 2`` where the written equation divides
by zero (before SymPy cancels it), and ``a \\ne 0`` with the ``a = 0`` case where a symbolic
linear solve divides by a parameter."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from sympy import (
    Eq,
    Pow,
    cot,
    csc,
    latex,
    nan,
    pi,
    preorder_traversal,
    sec,
    simplify,
    solve,
    tan,
    together,
    zoo,
)
from sympy.functions.elementary.trigonometric import TrigonometricFunction

from app.modules.math.schemas import EquationInput
from app.modules.math.solve.declines import sympy_decline
from app.modules.math.solve.parse import SolveServiceError, parse_expression
from app.modules.math.solve.root_latex import expr_equal


def _written_sides(lhs: str, rhs: str, variables: list[str]) -> tuple[Any, ...]:
    """Both sides as they were written, or nothing where one can't be read."""
    try:
        return tuple(
            parse_expression(side, variables, real=True, evaluate=False) for side in (lhs, rhs)
        )
    except SolveServiceError:
        return ()


def _zero_power_bases(sides: tuple[Any, ...], variable: str) -> list[Any]:
    """What is raised to the power 0 (``x^0``, ``(x - 1)^0``): 1 for every value but its zeros."""
    powers = [
        node.base
        for side in sides
        for node in preorder_traversal(side)  # in the order written, the same on every run
        if isinstance(node, Pow)
        and node.exp.is_zero
        and variable in map(str, node.base.free_symbols)
    ]
    return list(dict.fromkeys(powers))


def zero_power_bases(lhs: str, rhs: str, variable: str) -> list[Any]:
    """Those of an equation as it was written."""
    return _zero_power_bases(_written_sides(lhs, rhs, [variable]), variable)


def leaves_out_endless_values(data: EquationInput) -> bool:
    """``tan(x)`` or a sine or cosine it divides by: undefined again every turn, so the values
    an identity such as ``sin(x)/cos(x) = tan(x)`` leaves out can't all be named. ``tan(1)`` is a
    number."""
    for side in _written_sides(data.lhs, data.rhs, data.variables):
        turning = side.atoms(tan, cot, sec, csc)
        turning |= side.as_numer_denom()[1].atoms(TrigonometricFunction)
        if any(str(s) in data.variables for call in turning for s in call.free_symbols):
            return True
    return False


def _is_a_line(inside: Any, symbol: Any) -> bool:
    polynomial = inside.as_poly(symbol)
    return polynomial is not None and polynomial.degree() == 1


def holds_where_undefined(data: EquationInput, difference: Any, x: Any) -> bool:
    """``tan(x)cos(x) = 1`` comes down to ``sin(x) = 1``, true only where ``tan(x)`` is not
    defined."""
    if not leaves_out_endless_values(data):
        return False
    sides = _written_sides(data.lhs, data.rhs, data.variables)
    symbol = next((s for side in sides for s in side.free_symbols if str(s) == str(x)), x)
    insides = {call.args[0] for side in sides for call in side.atoms(TrigonometricFunction)}
    if any(inside.has(symbol) and not _is_a_line(inside, symbol) for inside in insides):
        return True  # ``tan(x^2)``: where it has no value is not worked out
    # Where an inside is a quarter turn: ``tan(2x)`` has no value at pi/4.
    turns = [
        (pi * n / 2 - line.coeff_monomial(1)) / line.coeff_monomial(symbol)
        for inside in insides
        if _is_a_line(inside, symbol) and (line := inside.as_poly(symbol))
        for n in range(4)
    ]
    out = [at for at in turns if any(s.subs(symbol, at).has(zoo, nan) for s in sides)]
    plain = simplify(difference) if out else difference
    return any(plain.subs(x, at).is_zero for at in out)


def original_domain_conditions(data: EquationInput, sym: Any) -> tuple[list[Any], list[str]]:
    """Restrictions from the original syntax, before SymPy cancellation."""
    excluded: list[Any] = []
    conditions: list[str] = []
    sides = _written_sides(data.lhs, data.rhs, data.variables)
    never_zero = _zero_power_bases(sides, str(sym))
    if not all(base.is_polynomial(*base.free_symbols) for base in never_zero):
        # ``sin(x)^0``: ``solve`` names two of the zeros it leaves out, and there is no end of them.
        raise SolveServiceError("The values a zero power leaves out can't all be named")
    never_zero += [side.as_numer_denom()[1] for side in sides]
    for part in never_zero:
        parsed_sym = next(
            (item for item in getattr(part, "free_symbols", set()) if str(item) == str(sym)),
            None,
        )
        if parsed_sym is None:
            continue
        roots: list[Any] = []
        with sympy_decline():
            roots = solve(Eq(part, 0), parsed_sym)
        for value in roots:
            if any(expr_equal(value, seen) for seen in excluded):
                continue
            excluded.append(value)
            conditions.append(rf"{latex(sym)} \ne {latex(value)}")
    return excluded, conditions


def _parameter_solution_conditions(
    lhs: Any,
    rhs: Any,
    sym: Any,
    raw_solutions: list[dict[Any, Any]],
) -> tuple[list[str], list[str]]:
    """Conditions and zero-coefficient branches for symbolic linear solves."""
    conditions: list[str] = []
    cases: list[str] = []
    for solution in raw_solutions:
        value = solution.get(sym)
        if value is None:
            continue
        denominator = together(value).as_numer_denom()[1]
        denominator_symbols: set[Any] = set(getattr(denominator, "free_symbols", set()))
        if denominator != 1 and denominator_symbols and sym not in denominator_symbols:
            condition = rf"{latex(denominator)} \ne 0"
            if condition not in conditions:
                conditions.append(condition)
    with sympy_decline():
        polynomial = (lhs - rhs).as_poly(sym)
        if polynomial is None or polynomial.degree() != 1:
            return conditions, cases
        coefficient = simplify(polynomial.coeff_monomial(sym))
        constant = simplify(polynomial.coeff_monomial(1))
        parameters = sorted(coefficient.free_symbols - {sym}, key=str)
        if len(parameters) != 1:
            return conditions, cases
        parameter = parameters[0]
        zero_values = solve(Eq(coefficient, 0), parameter)
        if len(zero_values) != 1:
            return conditions, cases
        zero_value = zero_values[0]
        condition = rf"{latex(parameter)} \ne {latex(zero_value)}"
        # Prefer the readable parameter condition over an equivalent
        # denominator != 0 spelling.
        conditions = [item for item in conditions if item != rf"{latex(coefficient)} \ne 0"]
        if condition not in conditions:
            conditions.append(condition)
        collapsed = simplify(constant.subs(parameter, zero_value))
        if collapsed.is_zero:
            cases.append(
                rf"{latex(parameter)} = {latex(zero_value)}:\; {latex(sym)} \in \mathbb{{R}}"
            )
        elif not collapsed.free_symbols:
            cases.append(rf"{latex(parameter)} = {latex(zero_value)}:\; \text{{no solution}}")
    return conditions, cases


def where_defined(key_steps: list[Any], conditions: list[str]) -> list[Any]:
    """The working of an equation that leaves values out: ``x/x + x = x + 1`` is true for every
    value but 0, which its card leaves out."""
    if not conditions:
        return key_steps
    return [
        replace(step, label="True wherever both sides are defined")
        if step.label.startswith("True for every value")
        else step
        for step in key_steps
    ]
