"""∫, ∑, ∏, lim and d/dx on an expression already read, refused when SymPy leaves it unworked."""

from __future__ import annotations

from typing import Any

import sympy as sp

from app.modules.math.solve.antiderivative import readable_antiderivative, textbook_antiderivative
from app.modules.math.solve.calculus import absolute_logs, definite_integral, limit_value
from app.services.solving import SolveServiceError

# Terms added one by one; a longer sum needs a closed form.
_MAX_TERMS = 2000
_UNWORKED = (
    sp.Integral,
    sp.Sum,
    sp.Product,
    sp.Limit,
    sp.Derivative,
    sp.AccumBounds,
    sp.nan,
    sp.zoo,
)


def _worked(value: Any) -> Any:
    if value.has(*_UNWORKED):
        raise SolveServiceError("no value")
    return value


def derivative(body: Any, var: Any, order: int) -> Any:
    return _worked(sp.diff(body, var, order))


def indefinite(body: Any, var: Any) -> Any:
    found = textbook_antiderivative(body, var)
    if not readable_antiderivative(found, body):
        raise SolveServiceError("no antiderivative a student reads")
    return _worked(absolute_logs(found, body, var))


def definite(body: Any, var: Any, low: Any, high: Any) -> Any:
    return _worked(definite_integral(body, var, low, high))


def limit_of(body: Any, var: Any, point: Any, side: str) -> Any:
    return _worked(limit_value(body, var, point, side))


def total(body: Any, index: Any, low: Any, high: Any, *, product: bool) -> Any:
    """∑ or ∏ over whole steps from ``low`` to ``high``."""
    if low.is_number and high.is_number and high != sp.oo:
        if not (low.is_Integer and high.is_Integer and 0 <= high - low < _MAX_TERMS):
            raise SolveServiceError("no whole steps")
    elif low.is_infinite or low.is_integer is False or (high != sp.oo and high.is_integer is False):
        raise SolveServiceError("no whole steps")
    series = sp.Product if product else sp.Sum
    return _worked(series(body, (index, low, high)).doit())
