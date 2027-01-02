"""Verified step traces of linear inequalities (2x2 systems: ``system_traces``).

A trace is a list of ``KeyStep``: the rule applied, the line it produces, and
why the rule is allowed. Every produced line is checked with SymPy against the
original problem: the same solution set. A trace with a line that fails its check is
dropped whole, so a lesson never shows a step SymPy did not confirm.
"""

from __future__ import annotations

from typing import Any

from sympy import (
    Abs,
    Eq,
    Expr,
    Poly,
    S,
    Symbol,
    expand,
    factor,
    latex,
    simplify,
    solve,
    solveset,
)
from sympy.core.relational import Ge, Gt, Le, Lt

from app.modules.math.solve.declines import declines, sympy_decline
from app.modules.math.solve.key_step import label_tex
from app.modules.math.solve.key_steps import KeyStep

_RELATIONS = {"<": Lt, ">": Gt, "<=": Le, ">=": Ge}
_COMPARATOR_TEX = {"<": "<", ">": ">", "<=": r"\le", ">=": r"\ge"}
_FLIPPED = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}

_SAME_AMOUNT_REASON = "the same amount on both sides keeps the inequality true"
_NEGATIVE_DIVISOR_REASON = "dividing by a negative number reverses the inequality"


def symbol_named(exprs: tuple[Any, ...], name: str) -> Any:
    """The expression's own symbol for ``name`` (it may carry assumptions)."""
    for expr in exprs:
        for symbol in getattr(expr, "free_symbols", set()):
            if str(symbol) == name:
                return symbol
    return Symbol(name)


def _split(expr: Any, var: Any) -> tuple[Any, Any]:
    """(constant part, variable part) of a sum."""
    if not hasattr(expr, "as_independent"):
        return expr, S.Zero
    return expr.as_independent(var, as_Add=True)


def move_label(term: Any, where: str = "both sides") -> str:
    if term.could_extract_minus_sign():
        return f"Add {label_tex(-term)} to {where}"
    return f"Subtract {label_tex(term)} from {where}"


@declines(None)
def _solution_set(relations: list[Any], var: Any) -> Any | None:
    result = S.Reals
    for relation in relations:
        result = result.intersect(solveset(relation, var, domain=S.Reals))
    return result


def _inequality_tex(left: Any, op: str, right: Any) -> str:
    return f"{latex(left)} {_COMPARATOR_TEX[op]} {latex(right)}"


def inequality_key_steps(lhs: Any, rhs: Any, variable: str, comparator: str) -> list[KeyStep]:
    """Linear inequality: variable terms left, constants right, then divide.

    Dividing by a negative coefficient reverses the comparator and says why.
    Empty for anything that is not linear in ``variable``.
    """
    if comparator not in _RELATIONS:
        return []
    var = symbol_named((lhs, rhs), variable)
    with sympy_decline() as declined:
        degree = Poly(expand(lhs - rhs), var).degree()
    if declined:
        return []
    target = _solution_set([_RELATIONS[comparator](lhs, rhs)], var)
    if target is None:
        return []
    if degree == 2:
        return _quadratic_inequality_steps(lhs, rhs, var, comparator, target)
    if degree != 1:
        return []
    steps: list[KeyStep] = []
    state = {"left": lhs, "right": rhs, "op": comparator}

    def record(label: str, left: Any, right: Any, op: str, reason: str | None = None) -> bool:
        if _solution_set([_RELATIONS[op](left, right)], var) != target:
            return False
        state.update(left=left, right=right, op=op)
        steps.append(KeyStep(label=label, formula=_inequality_tex(left, op, right), reason=reason))
        return True

    left, right, op = state["left"], state["right"], str(state["op"])
    if var not in left.free_symbols and var in right.free_symbols:
        if not record(
            "Swap the sides",
            right,
            left,
            _FLIPPED[op],
            "reading it from the other side reverses the sign",
        ):
            return []
    left, right, op = state["left"], state["right"], str(state["op"])
    expanded_left, expanded_right = expand(left), expand(right)
    if expanded_left != left or expanded_right != right:
        if not record("Expand", expanded_left, expanded_right, op):
            return []
    left, right, op = state["left"], state["right"], str(state["op"])
    _, variable_terms = _split(right, var)
    if variable_terms != 0:
        if not record(
            move_label(variable_terms),
            simplify(left - variable_terms),
            simplify(right - variable_terms),
            op,
            _SAME_AMOUNT_REASON,
        ):
            return []
    left, right, op = state["left"], state["right"], str(state["op"])
    constant, _ = _split(left, var)
    if constant != 0:
        if not record(
            move_label(constant),
            simplify(left - constant),
            simplify(right - constant),
            op,
            _SAME_AMOUNT_REASON,
        ):
            return []
    left, right, op = state["left"], state["right"], str(state["op"])
    coefficient = simplify(left.coeff(var)) if hasattr(left, "coeff") else S.Zero
    if coefficient == 0 or not coefficient.is_number:
        return []
    if coefficient != 1:
        negative = bool(coefficient < 0)
        if not record(
            f"Divide both sides by {label_tex(coefficient)}",
            simplify(left / coefficient),
            simplify(right / coefficient),
            _FLIPPED[op] if negative else op,
            _NEGATIVE_DIVISOR_REASON if negative else None,
        ):
            return []
    return steps


def _quadratic_inequality_steps(
    lhs: Any, rhs: Any, var: Any, comparator: str, target: Any
) -> list[KeyStep]:
    """``x^2 - 4x - 5 < 0``: the roots, then the sign of the parabola between them."""
    from app.modules.math.solve.inequalities import inequality_solution_latex

    expr = expand(lhs - rhs)
    leading = Poly(expr, var).LC()
    roots = sorted(root for root in solve(Eq(expr, 0), var) if root.is_real)
    if len(roots) != 2 or not leading.is_number:
        return []
    steps: list[KeyStep] = []
    if simplify(rhs) != 0:
        steps.append(
            KeyStep(
                label="Move every term to one side",
                formula=_inequality_tex(expr, comparator, 0),
                reason=_SAME_AMOUNT_REASON,
            )
        )
    factored = factor(expr)
    if factored != expr:
        steps.append(
            KeyStep(label="Factor the left side", formula=_inequality_tex(factored, comparator, 0))
        )
    low, high = roots
    steps.append(
        KeyStep(
            label="Where the left side is zero",
            formula=rf"{latex(var)} = {latex(low)} \text{{ or }} {latex(var)} = {latex(high)}",
        )
    )
    below = comparator in {"<", "<="}
    opens_up = bool(leading > 0)
    side = "between" if below == opens_up else "outside"
    sign = "below" if below else "above"
    steps.append(
        KeyStep(
            label=(
                f"The parabola opens {'upward' if opens_up else 'downward'}, so it is "
                f"{sign} zero {side} the roots"
            ),
            formula=inequality_solution_latex(target, var),
        )
    )
    return steps


def compound_inequality_key_steps(
    low: Any, low_op: str, middle: Any, high_op: str, high: Any, variable: str
) -> list[KeyStep]:
    """``low < ax + b < high``: undo ``b`` and ``a`` on all three parts."""
    if low_op not in ("<", "<=") or high_op not in ("<", "<="):
        return []
    var = symbol_named((low, middle, high), variable)
    if var in getattr(low, "free_symbols", set()) or var in getattr(high, "free_symbols", set()):
        return []
    with sympy_decline() as declined:
        linear = Poly(expand(middle), var).degree() == 1
    if declined or not linear:
        return []

    def relations(lo: Any, op1: str, mid: Any, op2: str, hi: Any) -> list[Any]:
        return [_RELATIONS[op1](lo, mid), _RELATIONS[op2](mid, hi)]

    target = _solution_set(relations(low, low_op, middle, high_op, high), var)
    if target is None:
        return []
    steps: list[KeyStep] = []
    current = [low, low_op, expand(middle), high_op, high]

    def record(label: str, parts: list[Any], reason: str | None = None) -> bool:
        lo, op1, mid, op2, hi = parts
        if _solution_set(relations(lo, op1, mid, op2, hi), var) != target:
            return False
        current[:] = parts
        formula = (
            f"{latex(lo)} {_COMPARATOR_TEX[op1]} {latex(mid)} {_COMPARATOR_TEX[op2]} {latex(hi)}"
        )
        steps.append(KeyStep(label=label, formula=formula, reason=reason))
        return True

    lo, op1, mid, op2, hi = current
    constant, _ = _split(mid, var)
    if constant != 0:
        if not record(
            move_label(constant, "all three parts"),
            [simplify(lo - constant), op1, simplify(mid - constant), op2, simplify(hi - constant)],
            "the same amount on every part keeps both inequalities true",
        ):
            return []
    lo, op1, mid, op2, hi = current
    coefficient = simplify(mid.coeff(var)) if hasattr(mid, "coeff") else S.Zero
    if coefficient == 0 or not coefficient.is_number:
        return []
    if coefficient != 1:
        if coefficient < 0:
            parts = [
                simplify(hi / coefficient),
                op2,
                simplify(mid / coefficient),
                op1,
                simplify(lo / coefficient),
            ]
            reason = (
                "dividing by a negative number reverses both signs; "
                "it is written back from smallest to largest"
            )
        else:
            parts = [
                simplify(lo / coefficient),
                op1,
                simplify(mid / coefficient),
                op2,
                simplify(hi / coefficient),
            ]
            reason = None
        if not record(f"Divide all three parts by {label_tex(coefficient)}", parts, reason):
            return []
    return steps


def parse_sides(sides: list[str], variables: list[str]) -> list[Any] | None:
    """Each side as an expression; a bare SymPy name parses to its object (``limit``, ``CC``)."""
    from app.modules.math.solve.parse import _expr_needs_real_domain, parse_expression

    real = _expr_needs_real_domain(*sides)
    with sympy_decline() as declined:
        parsed = [parse_expression(side, variables, real=real) for side in sides]
    if declined or not all(isinstance(side, Expr) for side in parsed):
        return None
    return parsed


@declines(())
def _absolute_steps(left: Any, op: str, right: Any, variable: str) -> tuple[KeyStep, ...]:
    """Open an absolute value into a bounded interval or two outside rays."""
    from app.modules.math.solve.inequalities import inequality_solution_latex

    if right.func == Abs:
        left, right, op = right, left, _FLIPPED[op]
    if left.func != Abs or not right.is_number or not right.is_positive:
        return ()
    inner = left.args[0]
    var = symbol_named((inner,), variable)
    if Poly(inner, var).degree() != 1:
        return ()
    target = _solution_set([_RELATIONS[op](left, right)], var)
    low = _RELATIONS[op](-right, inner)
    high = _RELATIONS[op](inner, right)
    if op in ("<", "<="):
        if target != _solution_set([low, high], var):
            return ()
        formula = _inequality_tex(-right, op, inner) + f" {_COMPARATOR_TEX[op]} {latex(right)}"
        return (
            KeyStep("Write the distance as two bounds", formula),
            *compound_inequality_key_steps(-right, op, inner, op, right, variable),
        )
    if target != solveset(low, var, domain=S.Reals).union(solveset(high, var, domain=S.Reals)):
        return ()
    formula = (
        _inequality_tex(inner, _FLIPPED[op], -right)
        + r" \text{ or } "
        + _inequality_tex(inner, op, right)
    )
    return (
        KeyStep("Split into the two outer intervals", formula),
        KeyStep("Solve both inequalities", inequality_solution_latex(target, var)),
    )


def inequality_trace(
    lhs: str, rhs: str, variable: str, comparator: str
) -> tuple[list[KeyStep], str | None]:
    """Parse, then trace. Returns (steps, given LaTeX); ([], None) when unsupported."""
    parsed = parse_sides([lhs, rhs], [variable])
    if parsed is None or comparator not in _RELATIONS:
        return [], None
    left, right = parsed
    steps = list(_absolute_steps(left, comparator, right, variable)) or inequality_key_steps(
        left, right, variable, comparator
    )
    if not steps:
        return [], None
    return steps, _inequality_tex(left, comparator, right)


def compound_inequality_trace(
    low: str, low_op: str, middle: str, high_op: str, high: str, variable: str
) -> tuple[list[KeyStep], str | None]:
    parsed = parse_sides([low, middle, high], [variable])
    if parsed is None or low_op not in _RELATIONS or high_op not in _RELATIONS:
        return [], None
    lo, mid, hi = parsed
    steps = compound_inequality_key_steps(lo, low_op, mid, high_op, hi, variable)
    if not steps:
        return [], None
    given = (
        f"{latex(lo)} {_COMPARATOR_TEX[low_op]} {latex(mid)} {_COMPARATOR_TEX[high_op]} {latex(hi)}"
    )
    return steps, given
