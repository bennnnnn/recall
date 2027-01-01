"""Separate complete equations from formula definitions on the left of '='."""

from __future__ import annotations

import re

from sympy import Expr, Symbol

from app.modules.math.tool_check import written_relations
from app.services.stem.question_parts import PART_NAMES

_PART = re.compile(rf"(?:^|[\s,;:.?!])\(?(?:{PART_NAMES}|\d+)\)$", re.IGNORECASE)


def compound_left(head: str, name: str) -> bool:
    """An operator or factor before the variable belongs to the equation.
    A separate homework part label before a definition does not."""
    prefix = head[: len(head) - len(name)]
    # Adjacent symbols or a numeric coefficient are a product, even
    # when the multiplication sign is omitted.
    if prefix[-1:].isalpha():
        return True
    before = prefix.rstrip()
    if not before or before[-1] not in "+-*/^0123456789)":
        return False
    return not (before != prefix and _PART.search(before))


def affine_functions(text: str) -> list[Expr]:
    """Isolate y in complete linear relations. Reading both sides unevaluated
    keeps a cancelled denominator from turning a punctured curve into a line."""
    from sympy import linear_eq_to_matrix
    from sympy.solvers.solveset import NonlinearError

    x, y = Symbol("x"), Symbol("y")
    functions: list[Expr] = []
    for lhs, op, rhs in written_relations(text, evaluate=False):
        if op != "=" or not {y} <= (lhs.free_symbols | rhs.free_symbols) <= {x, y}:
            continue
        try:
            coefficients, values = linear_eq_to_matrix([lhs, rhs], x, y)
        except NonlinearError:
            continue
        a, b = coefficients[0, 0] - coefficients[1, 0], coefficients[0, 1] - coefficients[1, 1]
        c = values[0] - values[1]
        if b.is_zero is False and all(v.is_real and v.is_finite for v in (a, b, c)):
            functions.append((c - a * x) / b)
    return functions
