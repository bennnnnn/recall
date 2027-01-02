"""Verified step traces of 2x2 linear systems, by substitution or elimination.

Every line is checked at SymPy's unique solution, as ``traces`` does for inequalities, and a trace
with a line that fails is dropped whole.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

from sympy import (
    Eq,
    Poly,
    Rational,
    Symbol,
    expand,
    ilcm,
    latex,
    nsimplify,
    simplify,
    solve,
)

from app.modules.math.response_intent import MathMethod
from app.modules.math.solve.declines import declines, sympy_decline
from app.modules.math.solve.display import in_decimals
from app.modules.math.solve.key_step import label_tex
from app.modules.math.solve.key_steps import KeyStep, equation_key_steps, equation_tex
from app.modules.math.solve.traces import parse_sides, symbol_named


def _substituted_tex(expr: Any, var: Any, value: Any) -> str:
    """``expr`` with ``var`` shown as ``(value)``, e.g. ``2 \\left(y + 1\\right) + 3 y``."""
    return _placeholder_tex(expr, {var: value})


def _placeholder_tex(expr: Any, values: dict[Any, Any]) -> str:
    """LaTeX of ``expr`` with each unknown shown as its parenthesized value."""
    replaced = expr
    shown: dict[str, Any] = {}
    for index, (var, value) in enumerate(values.items()):
        if var not in getattr(expr, "free_symbols", set()):
            continue
        name = f"QSUB{'ABCDEFGH'[index]}Q"
        replaced = replaced.subs(var, Symbol(name))
        shown[name] = value
    tex = str(latex(replaced))
    for name, value in shown.items():
        tex = tex.replace(name, rf"\left({latex(value)}\right)")
    return tex


def _linear_rows(pairs: list[tuple[Any, Any]], x: Any, y: Any) -> list[tuple[Any, Any, Any]] | None:
    """``a x + b y = c`` coefficients per equation; None if not linear with numbers."""
    rows: list[tuple[Any, Any, Any]] = []
    for lhs, rhs in pairs:
        with sympy_decline() as declined:
            poly = Poly(expand(lhs - rhs), x, y)
        if declined:
            return None
        if poly.total_degree() != 1:
            return None
        if any(sum(monomial) > 1 for monomial in poly.monoms()):
            return None
        a = poly.coeff_monomial(x)
        b = poly.coeff_monomial(y)
        k = poly.coeff_monomial(1)
        if not all(getattr(value, "is_number", False) for value in (a, b, k)):
            return None
        rows.append((a, b, -k))
    return rows


def _solved_for(lhs: Any, rhs: Any, candidates: tuple[Any, ...]) -> tuple[Any, Any] | None:
    """``y = 2x + 1`` → (y, 2x + 1) when one side is exactly one unknown."""
    for side, other in ((lhs, rhs), (rhs, lhs)):
        for var in candidates:
            if side == var and var not in other.free_symbols:
                return var, other
    return None


def _finish_single_variable(lhs: Any, rhs: Any, var: Any, value: Any, steps: list[KeyStep]) -> None:
    """Solve a one-unknown linear equation, ending on ``var = value``."""
    inner = equation_key_steps(lhs, rhs, str(var))
    steps.extend(inner)
    final = f"{latex(var)} = {latex(value)}"
    if not inner or inner[-1].formula != final:
        steps.append(KeyStep(label="Simplify", formula=final))


def system_key_steps(
    pairs: list[tuple[Any, Any]], variables: list[str], *, method: MathMethod | None = None
) -> list[KeyStep]:
    """Two linear equations in two unknowns: substitution or elimination.

    Substitution when one equation is already solved for an unknown or an
    unknown has coefficient ±1; otherwise elimination with integer multipliers.
    Every derived equation must hold at SymPy's unique solution.
    """
    if len(pairs) != 2 or len(variables) != 2:
        return []
    x = symbol_named(tuple(side for pair in pairs for side in pair), variables[0])
    y = symbol_named(tuple(side for pair in pairs for side in pair), variables[1])
    rows = _linear_rows(pairs, x, y)
    if rows is None:
        return []
    (a1, b1, _), (a2, b2, _) = rows
    if simplify(a1 * b2 - a2 * b1) == 0:
        return []
    with sympy_decline() as declined:
        solutions = solve([Eq(lhs, rhs) for lhs, rhs in pairs], [x, y], dict=True)
    if declined:
        return []
    if len(solutions) != 1 or x not in solutions[0] or y not in solutions[0]:
        return []
    solution = solutions[0]
    steps = None
    if method != MathMethod.ELIMINATION:
        steps = _substitution_steps(
            pairs, rows, x, y, solution, requested=method == MathMethod.SUBSTITUTION
        )
    if steps is None and method != MathMethod.SUBSTITUTION:
        steps = _elimination_steps(pairs, rows, x, y, solution)
    return steps or []


@declines(False)
def _holds(lhs: Any, rhs: Any, solution: dict[Any, Any]) -> bool:
    return bool(simplify(lhs.subs(solution) - rhs.subs(solution)) == 0)


def _substitution_steps(
    pairs: list[tuple[Any, Any]],
    rows: list[tuple[Any, Any, Any]],
    x: Any,
    y: Any,
    solution: dict[Any, Any],
    *,
    requested: bool,
) -> list[KeyStep] | None:
    isolated: tuple[int, Any, Any] | None = None
    steps: list[KeyStep] = []
    # An equation in one unknown ("4x = 8") gives that unknown's value first.
    for index, (a, b, _) in enumerate(rows):
        if (a == 0) != (b == 0):
            isolated = _isolate(pairs, index, y if a == 0 else x, steps)
            if isolated is None:
                return None
            break
    if isolated is None:
        for index, (lhs, rhs) in enumerate(pairs):
            found = _solved_for(lhs, rhs, (x, y))
            if found is not None:
                isolated = (index, found[0], found[1])
                break
    if isolated is None:
        for index, (a, b, _) in enumerate(rows):
            for var, coefficient in ((x, a), (y, b)):
                if coefficient in (1, -1):
                    isolated = _isolate(pairs, index, var, steps)
                    if isolated is None:
                        return None
                    break
            if isolated is not None:
                break
    if isolated is None and requested:
        # Both equations have nonzero coefficients here. Fractions are fine
        # when substitution is specifically requested.
        isolated = _isolate(pairs, 0, x, steps)
    if isolated is None:
        return None
    index, var, expression = isolated
    other = y if var == x else x
    lhs, rhs = pairs[1 - index]
    substituted_lhs = lhs.subs(var, expression)
    substituted_rhs = rhs.subs(var, expression)
    if not _holds(substituted_lhs, substituted_rhs, solution):
        return None
    steps.append(
        KeyStep(
            label=f"Substitute into equation ({2 - index})",
            formula=(
                f"{_substituted_tex(lhs, var, expression)} = "
                f"{_substituted_tex(rhs, var, expression)}"
            ),
            reason=f"both equations share the same {latex(var)}",
        )
    )
    _finish_single_variable(substituted_lhs, substituted_rhs, other, solution[other], steps)
    back = expression.subs(other, solution[other])
    if not _holds(var, back, solution):
        return None
    if other in expression.free_symbols:
        steps.append(
            KeyStep(
                label=f"Substitute {latex(other)} = {label_tex(solution[other])} back",
                formula=(
                    f"{latex(var)} = {_substituted_tex(expression, other, solution[other])}"
                    f" = {latex(simplify(back))}"
                ),
            )
        )
    return steps


def _isolate(
    pairs: list[tuple[Any, Any]], index: int, var: Any, steps: list[KeyStep]
) -> tuple[int, Any, Any] | None:
    """Solve equation ``index`` for ``var``; no step when it already reads ``var = …``."""
    found = _solved_for(*pairs[index], (var,))
    if found is not None:
        return index, var, found[1]
    expression = solve(Eq(*pairs[index]), var)
    if len(expression) != 1:
        return None
    steps.append(
        KeyStep(
            label=f"Solve equation ({index + 1}) for {latex(var)}",
            formula=equation_tex(var, expression[0]),
        )
    )
    return index, var, expression[0]


def _elimination_steps(
    pairs: list[tuple[Any, Any]],
    rows: list[tuple[Any, Any, Any]],
    x: Any,
    y: Any,
    solution: dict[Any, Any],
) -> list[KeyStep] | None:
    (a1, b1, c1), (a2, b2, c2) = rows
    if not all(getattr(value, "is_integer", False) for value in (a1, b1, c1, a2, b2, c2)):
        return None
    steps: list[KeyStep] = []
    standard = [(a * x + b * y, c) for a, b, c in rows]
    if any(
        expand(lhs) != expand(s_lhs) or rhs != s_rhs
        for (lhs, rhs), (s_lhs, s_rhs) in zip(pairs, standard, strict=True)
    ):
        steps.append(
            KeyStep(
                label="Write both equations as ax + by = c",
                formula=(f"{equation_tex(*standard[0])}, \\quad {equation_tex(*standard[1])}"),
            )
        )
    # Eliminate the unknown whose coefficients need the smaller common multiple;
    # a column with a zero has nothing to cancel.
    x_column = a1 != 0 and a2 != 0
    y_column = b1 != 0 and b2 != 0
    if not (x_column or y_column):
        return None
    eliminate_y = y_column and (
        not x_column or ilcm(int(abs(b1)), int(abs(b2))) <= ilcm(int(abs(a1)), int(abs(a2)))
    )
    first, second = (b1, b2) if eliminate_y else (a1, a2)
    common = ilcm(int(abs(first)), int(abs(second)))
    multipliers = (common // int(abs(first)), common // int(abs(second)))
    scaled: list[tuple[Any, Any, Any]] = []
    for index, ((a, b, c), multiplier) in enumerate(zip(rows, multipliers, strict=True)):
        scaled.append((a * multiplier, b * multiplier, c * multiplier))
        if multiplier != 1:
            steps.append(
                KeyStep(
                    label=f"Multiply equation ({index + 1}) by {multiplier}",
                    formula=equation_tex(a * multiplier * x + b * multiplier * y, c * multiplier),
                    reason=f"so the {latex(y if eliminate_y else x)} terms cancel",
                )
            )
    (sa1, sb1, sc1), (sa2, sb2, sc2) = scaled
    add = (sb1 if eliminate_y else sa1) == -(sb2 if eliminate_y else sa2)
    sign = 1 if add else -1
    kept = x if eliminate_y else y
    kept_coefficient = (sa1 + sign * sa2) if eliminate_y else (sb1 + sign * sb2)
    kept_constant = sc1 + sign * sc2
    if kept_coefficient == 0:
        return None
    combined = (kept_coefficient * kept, kept_constant)
    if not _holds(*combined, solution):
        return None
    steps.append(
        KeyStep(
            label="Add the equations" if add else "Subtract equation (2) from equation (1)",
            formula=equation_tex(*combined),
            reason=f"the {latex(y if eliminate_y else x)} terms cancel",
        )
    )
    value = solution[kept]
    if kept_coefficient != 1:
        steps.append(
            KeyStep(
                label=f"Divide both sides by {label_tex(kept_coefficient)}",
                formula=f"{latex(kept)} = {latex(value)}",
            )
        )
    other = y if eliminate_y else x
    lhs, rhs = pairs[0]
    substituted_lhs = lhs.subs(kept, value)
    substituted_rhs = rhs.subs(kept, value)
    if not _holds(substituted_lhs, substituted_rhs, solution):
        return None
    steps.append(
        KeyStep(
            label=f"Substitute {latex(kept)} = {label_tex(value)} into equation (1)",
            formula=(
                f"{_substituted_tex(lhs, kept, value)} = {_substituted_tex(rhs, kept, value)}"
            ),
        )
    )
    _finish_single_variable(substituted_lhs, substituted_rhs, other, solution[other], steps)
    return steps


def system_check_latex(
    pairs: list[tuple[Any, Any]],
    variables: list[str],
    solution: dict[Any, Any],
    typed: list[tuple[Any, Any]] | None = None,
) -> str | None:
    """``2(3) + 3(2) = 12 and (3) - (2) = 1``: each original equation at the solution.

    ``typed`` is the equations in the decimals they were written in, when ``pairs`` holds them as
    exact fractions: the check is proven on those and shown on these, at the card's values."""
    shown: list[str] = []
    for (lhs, rhs), (left, right) in zip(pairs, typed or pairs, strict=True):
        values: dict[Any, Any] = {}
        for name in variables:
            var = symbol_named((lhs, rhs), name)
            if var in lhs.free_symbols or var in rhs.free_symbols:
                if var not in solution:
                    return None
                values[var] = in_decimals(solution[var]) if typed else solution[var]
        if not _holds(lhs, rhs, solution):
            return None
        shown.append(f"{_placeholder_tex(left, values)} = {_placeholder_tex(right, values)}")
    return "\n".join(shown)


def system_trace(
    equations: list[tuple[str, str]], variables: list[str], *, method: MathMethod | None = None
) -> tuple[list[KeyStep], str | None, str | None]:
    """Parse, then trace a 2x2 linear system: (steps, given LaTeX, check LaTeX)."""
    if len(equations) != 2 or len(variables) != 2:
        return [], None, None
    parsed = parse_sides([side for pair in equations for side in pair], variables)
    if parsed is None:
        return [], None, None
    pairs = [(parsed[0], parsed[1]), (parsed[2], parsed[3])]
    traced = _system_trace(pairs, variables, method=method)
    decimals = any("." in side for pair in equations for side in pair)
    if decimals and (not traced[0] or any(map(_ENDLESS_DECIMAL.search, _texts(traced)))):
        # 2.28571428571429 is 16/7, as the answer's card says; and a decimal's rounding made a
        # step look false (``x = -13.8`` in ``-x + 5y = -1.2``), so no working was shown.
        exact = [
            (nsimplify(lhs, rational=True), nsimplify(rhs, rational=True)) for lhs, rhs in pairs
        ]
        steps, given, check = _system_trace(exact, variables, method=method, typed=pairs)
        traced = [_to_the_cards_form(step) for step in steps], given, check
    return _without_point_zero(traced)


_FRACTION_FOUND = re.compile(r"[A-Za-z]\w* (?:= .* )?= (-? ?)\\frac\{(\d+)\}\{(\d+)\}")


def _to_the_cards_form(step: KeyStep) -> KeyStep:
    """``x = 3/2 = 1.5`` where the card writes that value as a decimal."""
    found = _FRACTION_FOUND.fullmatch(step.formula)
    if found is None:
        return step
    value = Rational(int(found[2]), int(found[3])) * (-1 if found[1] else 1)
    ended = in_decimals(value)
    if not ended.is_Float:
        return step
    return replace(step, formula=f"{step.formula} = {latex(ended)}")


_SystemTrace = tuple[list[KeyStep], str | None, str | None]
_ENDLESS_DECIMAL = re.compile(r"\d\.\d{10}")
_POINT_ZERO = re.compile(r"(?<=\d)\.0(?!\d)")


def _texts(traced: _SystemTrace) -> Iterator[str]:
    steps, _, check = traced
    for step in steps:
        yield step.label
        yield step.formula
    yield check or ""


def _without_point_zero(traced: _SystemTrace) -> _SystemTrace:
    """``x = 15``, not ``15.0``, beside a card that says 15."""
    steps, given, check = traced
    whole = [
        replace(
            step,
            label=_POINT_ZERO.sub("", step.label),
            formula=_POINT_ZERO.sub("", step.formula),
        )
        for step in steps
    ]
    return whole, given, _POINT_ZERO.sub("", check) if check else check


def _system_trace(
    pairs: list[tuple[Any, Any]],
    variables: list[str],
    *,
    method: MathMethod | None,
    typed: list[tuple[Any, Any]] | None = None,
) -> _SystemTrace:
    steps = system_key_steps(pairs, variables, method=method)
    if not steps:
        return [], None, None
    everything = tuple(side for pair in pairs for side in pair)
    symbols = [symbol_named(everything, name) for name in variables]
    with sympy_decline() as declined:
        solution = solve([Eq(lhs, rhs) for lhs, rhs in pairs], symbols, dict=True)[0]
    if declined:
        return [], None, None
    given = r", \quad ".join(equation_tex(lhs, rhs) for lhs, rhs in typed or pairs)
    return steps, given, system_check_latex(pairs, variables, solution, typed)
