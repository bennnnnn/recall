"""Whether an equation is true over a whole stretch of values, which ``solve()`` never says:
``sqrt((x - 10)^2) = x - 10`` is, for every x >= 10, and it lists none of them; of
``(x - 1)ln(e^x) = (x - 1)x``, true for every real x, it lists 1 alone."""

from __future__ import annotations

from itertools import pairwise
from typing import Any

from sympy import Abs, N, Pow, Rational, Symbol, fraction, log, nsimplify, solve, together

from app.modules.math.solve.declines import declines
from app.modules.math.solve.real_domain import DomainRule, rejection
from app.services.solving import SolveServiceError

# Odd fractions: a stretch where both hold is one that holds all along, not two lone roots.
_STEPS = (Rational(53, 97), Rational(71, 173))
_LETTERS = (Rational(163, 89), Rational(-211, 83))


@declines(None)
def holds_over_a_stretch(difference: Any, variable: str) -> bool | None:
    """``difference`` (left side less right) is zero over some stretch of ``variable``.

    Between two neighbouring turning points it is one smooth formula, which is zero all along or
    only at lone points, so two odd values in each stretch settle it. None when that cannot be
    worked out.
    """
    # ``x^0.5`` is exactly a root: a decimal's rounding is no zero.
    difference = nsimplify(difference, rational=True)
    x = next((s for s in difference.free_symbols if str(s) == variable), Symbol(variable))
    others = sorted(difference.free_symbols - {x}, key=str)
    for first in _LETTERS if others else (Rational(0),):
        known = difference.subs({s: first + Rational(n, 7) for n, s in enumerate(others)})
        for pair in _between(_turning_points(known, x)):
            if all(_is_zero(known.subs(x, value)) for value in pair):
                return True
    return False


def _between(points: list[Any]) -> list[tuple[Any, ...]]:
    """Two odd values in each stretch the points cut the reals into, and some farther out."""
    turns = sorted({Rational(0), *points}, key=N)
    ends = [(turns[0], turns[0] - 1), (turns[0], turns[0] - 4), *pairwise(turns)]
    ends += [(turns[-1], turns[-1] + 1), (turns[-1], turns[-1] + 4)]
    return [tuple(a + (b - a) * step for step in _STEPS) for a, b in ends]


@declines(True)
def leaves_a_value_out(rules: tuple[DomainRule, ...], variable: str) -> bool:
    """A real value breaks one of ``rules``: ``sqrt(x)`` leaves out the negatives and ``log(x^2)``
    zero alone, but ``sqrt(x^2 + 1)`` nothing. True when that cannot be worked out, as with
    another letter inside (``ln(x + a)``)."""
    for rule in rules:
        if len(rule.inside.free_symbols) > 1:
            return True
        x = next(s for s in rule.inside.free_symbols if str(s) == variable)
        turns = _zeros_and_poles(rule.inside, x)
        # The stretches first, between rounded ends: a quartic's exact roots take seconds.
        rounded = [Rational(str(N(turn, 20))) for turn in turns]
        for value in (*(value for pair in _between(rounded) for value in pair), *turns):
            if rejection((rule,), variable, value) is not None:
                return True
    return False


def bends(expr: Any) -> bool:
    """It holds a root, an absolute value or a logarithm of a letter, so it can be zero along one
    stretch and not another."""
    roots = {node for node in expr.atoms(Pow) if node.exp.is_number and not node.exp.is_integer}
    return any(node.free_symbols for node in expr.atoms(Abs, log) | roots)


def _turning_points(expr: Any, x: Any) -> list[Any]:
    """Where a root, an absolute value or a logarithm in ``expr`` has nothing inside."""
    insides = {node.args[0] for node in expr.atoms(Abs, log)}
    insides |= {node.base for node in expr.atoms(Pow) if not node.exp.is_integer}
    return [turn for inside in insides if inside.has(x) for turn in _zeros_and_poles(inside, x)]


def _zeros_and_poles(inside: Any, x: Any) -> list[Any]:
    """Where ``inside`` can change its sign: ``1/((x - 10)^2 - 1)`` is never zero, and is below
    zero between 9 and 11."""
    roots = [
        root
        for part in fraction(together(inside))
        if part.has(x)
        for root in solve(part, x)
        if root.is_number
    ]
    for root in roots:
        if root.is_real is None and abs(N(root).as_real_imag()[1]) < 1e-9:
            # A cubic's three real roots, written with i: left out, two stretches read as one.
            raise SolveServiceError("A turning point can't be told real or not")
    return [root for root in roots if root.is_real]


def _is_zero(value: Any) -> bool:
    """Exactly zero, or so close that no digit of it can be told: ``e^(-400)`` is not."""
    if value.is_zero:
        return True
    return all(part == 0 or part._prec == 1 for part in N(value, 30).as_real_imag())
