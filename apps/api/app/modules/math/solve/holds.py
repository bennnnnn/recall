"""Whether an equation is true over a whole stretch of values, which ``solve()`` never says:
``sqrt((x - 10)^2) = x - 10`` is, for every x >= 10, and it lists none of them; of
``(x - 1)ln(e^x) = (x - 1)x``, true for every real x, it lists 1 alone."""

from __future__ import annotations

from itertools import pairwise
from typing import Any

from sympy import Abs, N, Pow, Rational, Symbol, log, solve

from app.modules.math.solve.declines import declines
from app.modules.math.solve.real_domain import DomainRule, rejection

# Fractions no homework equation has as a lone root: one that holds here holds round it too.
_STEP = Rational(53, 97)
_LETTERS = (Rational(163, 89), Rational(-211, 83))


@declines(None)
def holds_over_a_stretch(difference: Any, variable: str) -> bool | None:
    """``difference`` (left side less right) is zero over some stretch of ``variable``.

    Between two neighbouring turning points it is one smooth formula, which is zero all along or
    only at lone points, so one odd value in each stretch settles it. None when that cannot be
    worked out.
    """
    x = next((s for s in difference.free_symbols if str(s) == variable), Symbol(variable))
    others = sorted(difference.free_symbols - {x}, key=str)
    for first in _LETTERS if others else (Rational(0),):
        known = difference.subs({s: first + Rational(n, 7) for n, s in enumerate(others)})
        if any(_is_zero(known.subs(x, value)) for value in _between(_turning_points(known, x))):
            return True
    return False


def _between(points: list[Any]) -> list[Any]:
    """One odd value in each stretch the points cut the reals into, and some farther out."""
    turns = sorted({Rational(0), *points}, key=N)
    between = [a + (b - a) * _STEP for a, b in pairwise(turns)]
    return [
        turns[0] - 4 * _STEP,
        turns[0] - _STEP,
        *between,
        turns[-1] + _STEP,
        turns[-1] + 4 * _STEP,
    ]


@declines(True)
def leaves_a_value_out(rules: tuple[DomainRule, ...], variable: str) -> bool:
    """A real value breaks one of ``rules``: ``sqrt(x)`` leaves out the negatives and ``log(x^2)``
    zero alone, but ``sqrt(x^2 + 1)`` nothing. True when that cannot be worked out."""
    for rule in rules:
        x = next(s for s in rule.inside.free_symbols if str(s) == variable)
        turns = [root for root in solve(rule.inside, x) if root.is_real and root.is_number]
        for value in (*turns, *_between(turns)):
            if rejection((rule,), variable, value) is not None:
                return True
    return False


def _turning_points(expr: Any, x: Any) -> list[Any]:
    """Where a root, an absolute value or a logarithm in ``expr`` has nothing inside."""
    insides = {node.args[0] for node in expr.atoms(Abs, log)}
    insides |= {node.base for node in expr.atoms(Pow) if not node.exp.is_integer}
    return [
        root
        for inside in insides
        if inside.has(x)
        for root in solve(inside, x)
        if root.is_real and root.is_number
    ]


def _is_zero(value: Any) -> bool:
    """Exactly zero, or so close that no digit of it can be told: ``e^(-400)`` is not."""
    if value.is_zero:
        return True
    return all(part == 0 or part._prec == 1 for part in N(value, 30).as_real_imag())
