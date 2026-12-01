"""A polynomial's graph framed on what it shows, and said in a line: its roots and turning.

"Graph y = x^2 - 4x + 3" was sampled from -10 to 10 with no word beside it: y ran up to
143, and the roots at 1 and 3 and the vertex at (2, -1) were squashed into the bottom of
the picture (pre-launch test, 2026-12-01). A polynomial of degree two or more, its
coefficients numbers, is framed on its real roots, its turning points and where it crosses
the y-axis, with room either side; a graph whose window the question states keeps it. The
line above the graph says those places (a straight line's slope and crossings too) from
SymPy's values, never the model's.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from sympy import CRootOf, Expr, Poly, Symbol, latex, real_roots

from app.modules.math.solve.declines import sympy_decline
from app.modules.math.solve.parse import parse_expression

# The narrowest window: a curve's places closer together than this are framed with room.
_LEAST_SPAN = 4.0
# Room either side of the places, as a share of the span between them.
_MARGIN = 0.25
_MOST_DEGREE = 6


@dataclass(frozen=True)
class PolynomialGraph:
    """What a polynomial's graph shows: its real roots and turning points (x, y), exact."""

    expr: Any
    variable: Any
    roots: tuple[Any, ...]
    turning: tuple[tuple[Any, Any], ...]
    y_intercept: Any

    @property
    def degree(self) -> int:
        return int(Poly(self.expr, self.variable).degree())


def polynomial_graph(expr: str, variable: str) -> PolynomialGraph | None:
    """The places of ``expr`` (a function of ``variable``), or None when it is no
    polynomial of degree one or more with number coefficients."""
    with sympy_decline() as declined:
        symbol = Symbol(variable)
        parsed = parse_expression(expr, [variable])
        if not isinstance(parsed, Expr) or parsed.free_symbols != {symbol}:
            return None
        if not parsed.is_polynomial(symbol):
            return None
        poly = Poly(parsed, symbol)
        if not 1 <= poly.degree() <= _MOST_DEGREE or not all(
            c.is_real and c.is_number for c in poly.all_coeffs()
        ):
            return None
        roots = tuple(dict.fromkeys(real_roots(poly)))
        slope = Poly(poly.diff(symbol), symbol)
        turning = tuple(
            (x, parsed.subs(symbol, x))
            for x in dict.fromkeys(real_roots(slope))
            # A flat place where the curve keeps its direction (x³ at 0) is no turning point.
            if slope.eval(float(x) - _nudge(x)) * slope.eval(float(x) + _nudge(x)) < 0
        )
        found = PolynomialGraph(parsed, symbol, roots, turning, parsed.subs(symbol, 0))
    return None if declined else found


def _nudge(x: Any) -> float:
    """A step off ``x`` small enough to stay between it and the next root of the slope."""
    return 1e-6 * max(1.0, abs(float(x)))


def framed_window(graph: PolynomialGraph) -> tuple[float, float] | None:
    """The x-range that shows every root, turning point and the y-intercept, with room; a
    straight line keeps the usual window (None): it has no places to frame."""
    if graph.degree < 2:
        return None
    xs = [0.0, *(float(x) for x in graph.roots), *(float(x) for x, _y in graph.turning)]
    low, high = min(xs), max(xs)
    span = max(high - low, _LEAST_SPAN)
    middle = (low + high) / 2
    reach = span * (0.5 + _MARGIN)
    return float(math.floor(middle - reach)), float(math.ceil(middle + reach))


def graph_caption(graph: PolynomialGraph) -> str:
    """The graph in a line or two: a parabola's vertex, then where it crosses each axis."""
    name = latex(graph.variable)
    curve = f"$y = {latex(graph.expr)}$"
    roots = [_at(name, root) for root in graph.roots]
    if not roots:
        crossing = "never meets the x-axis, and crosses"
    elif len(roots) == 1 and graph.degree == 2:
        crossing = f"touches the x-axis at {roots[0]}"
    else:
        crossing = f"crosses the x-axis at {_listed(roots)}"
    crossing = (
        f"{crossing}{'' if not roots else ', and'} the y-axis at {_at('y', graph.y_intercept)}."
    )
    if graph.degree == 2 and graph.turning:
        x, y = graph.turning[0]
        return f"The vertex of {curve} is at $({_value(x)}, {_value(y)})$. It {crossing}"
    if graph.degree == 1:
        slope = graph.expr.diff(graph.variable)
        return f"{curve} has slope ${_value(slope)}$. It {crossing}"
    return f"{curve} {crossing}"


def _value(value: Any) -> str:
    """Exact when SymPy writes it in radicals; a root it can only number, to three figures."""
    if value.has(CRootOf):
        return f"{float(value):.3g}"
    return str(latex(value))


def _at(name: str, value: Any) -> str:
    sign = r"\approx" if value.has(CRootOf) else "="
    return f"${name} {sign} {_value(value)}$"


def _listed(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"
