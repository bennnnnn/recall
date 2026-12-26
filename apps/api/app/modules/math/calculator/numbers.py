"""Powers, roots and factorials as a student means them, refused where they are no number."""

from __future__ import annotations

from typing import Any

import sympy as sp

from app.modules.math.calculator.symbols import Unreadable

# Past these a power, a factorial or a sum holds a worker for its whole time limit.
_MAX_EXPONENT = 400
_MAX_FACTORIAL = 500
_MAX_BITS = 8_000
# Terms looked at for a zero below, where the divisor is no polynomial.
_TERMS_TRIED = 30


def defined(value: Any) -> Any:
    """``1 ÷ 0`` and ``tan 90°`` are no number, and nothing worked from them is one: SymPy goes
    on to 1 ÷ tan 90° = 0."""
    if value.has(sp.zoo, sp.nan) or (value.has(sp.oo) and not value.is_infinite):
        raise Unreadable("undefined")
    return value


def _odd_roots(body: Any) -> list[Any]:
    """The cube roots and such of what may be negative, which SymPy takes as complex."""
    return [
        power
        for power in body.atoms(sp.Pow)
        if power.exp.is_Rational
        and power.exp.q % 2
        and power.exp.q > 1
        and not power.base.is_nonnegative
    ]


def real_odd_roots(body: Any) -> Any:
    """Each as the real root, ∛x of -8 being -2."""
    return body.xreplace(
        {p: sp.sign(p.base) ** p.exp.p * sp.Abs(p.base) ** p.exp for p in _odd_roots(body)}
    )


def refuse_odd_roots(body: Any, var: Any, low: Any) -> None:
    """From zero up ``∛x`` is one root either way; below it SymPy's is not the real one."""
    if any(p.base != var or not low.is_nonnegative for p in _odd_roots(body) if p.has(var)):
        raise Unreadable("a root of a negative")


def refuse_zero_divisors(divisors: list[Any], index: Any, low: Any, high: Any) -> None:
    """No term of a sum or product from ``low`` to ``high`` divides by zero."""
    if not low.is_Integer:
        return
    for divisor in divisors:
        if not divisor.has(index):
            continue
        poly = divisor.as_poly(index)
        if poly is not None and poly.domain.is_Exact:
            zeros = [root for root in poly.ground_roots() if root.is_Integer and root >= low]
        else:
            zeros = [n for n in range(low, low + _TERMS_TRIED) if divisor.subs(index, n) == 0]
        if any(not (high.is_number and zero > high) for zero in zeros):
            raise Unreadable("a term over zero")


def power_of(base: Any, exponent: Any) -> Any:
    if base.is_number and exponent.is_number:
        if abs(sp.N(exponent)) > _MAX_EXPONENT or (base == 0 and exponent <= 0):
            raise Unreadable("a power")
        if base != 0 and abs(sp.N(exponent * sp.log(sp.Abs(base), 2), 5)) > _MAX_BITS:
            raise Unreadable("a power of a power")
    elif exponent.is_Integer and abs(exponent) > 60:
        raise Unreadable("a power")
    # The cube root of -8 is -2, the root a student means, not SymPy's complex one.
    if exponent.is_Rational and exponent.q % 2 and exponent.q > 1 and base.is_negative:
        return (-1) ** exponent.p * (-base) ** exponent
    return base**exponent


def factorial_of(value: Any) -> Any:
    if value.is_number and not (value.is_Integer and 0 <= value <= _MAX_FACTORIAL):
        raise Unreadable("a factorial")
    return sp.factorial(value)


def binomial_of(n: Any, r: Any) -> Any:
    if (
        n.is_number
        and r.is_number
        and not (n.is_Integer and r.is_Integer and 0 <= r <= n <= _MAX_FACTORIAL)
    ):
        raise Unreadable("a choice")
    if r.is_Integer and not n.is_number:
        return sp.expand_func(sp.ff(n, r) / sp.factorial(r))
    return sp.binomial(n, r)
