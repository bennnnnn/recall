"""Powers, roots and factorials as a student means them, refused where they are no number."""

from __future__ import annotations

from typing import Any, Literal, NamedTuple

import sympy as sp
from sympy.functions.elementary.hyperbolic import HyperbolicFunction

from app.modules.math.calculator.operators import MAX_TERMS
from app.modules.math.calculator.symbols import Unreadable

# Past these a power, a factorial or a sum holds a worker for its whole time limit.
_MAX_EXPONENT = 400
_MAX_FACTORIAL = 500
_MAX_BITS = 8_000
# SymPy's simplify writes ``100000 ln 4`` as ln(4^100000), and does not return from a cosh to the
# power 1091/100.
_MAX_LOG_FACTOR = 100
_MAX_ROOT = 12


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


def counted(name: str, low: Any) -> Any:
    """What a sum counts with, known to be no less than where it starts."""
    if low.is_positive:
        return sp.Symbol(name, integer=True, positive=True)
    return sp.Symbol(name, integer=True, nonnegative=low.is_nonnegative or None)


class Needed(NamedTuple):
    """What a draft goes on with, kept because SymPy cancels it from ``n/n`` or ``ln n - ln n``."""

    value: Any
    # "nonzero" divides something, "positive" is a logarithm's base (SymPy takes a negative one
    # as complex), "count" is the n of n! (SymPy has a half's); "number" only has to be one.
    must: Literal["number", "nonzero", "positive", "count"]


# A number whatever they are given.
_ALWAYS_DEFINED = (
    sp.sin, sp.cos, sp.atan, sp.asin, sp.acos, sp.sinh, sp.cosh, sp.tanh, sp.asinh, sp.exp,
    sp.Abs, sp.floor, sp.ceiling, sp.sign,
)  # fmt: skip


def _is_defined(call: Any) -> bool:
    if isinstance(call, sp.Pow):
        return bool(call.exp.is_nonnegative or call.base.is_zero is False)
    if isinstance(call, sp.log):
        return bool(call.args[0].is_positive)
    if isinstance(call, sp.factorial | sp.binomial):
        return all(argument.is_nonnegative for argument in call.args)
    # Over complex numbers some have poles: arctan at i.
    return isinstance(call, _ALWAYS_DEFINED) and all(a.is_extended_real for a in call.args)


def surely(needed: Needed) -> bool:
    """So for any value of its letters, as far as SymPy can be believed: it holds that ``ln n``
    is finite at n = 0."""
    if needed.must == "positive":
        return bool(needed.value.is_positive)
    if needed.must == "count":
        return bool(needed.value.is_integer and needed.value.is_nonnegative)
    if needed.must == "nonzero":
        return needed.value.is_zero is False
    return all(_is_defined(call) for call in needed.value.atoms(sp.Function, sp.Pow))


def refuse_undefined_terms(needs: list[Needed], index: Any, low: Any, high: Any) -> None:
    """Every term of a sum or product from ``low`` to ``high`` is a number. Where that is not
    sure, the draft is declined."""
    if not all(surely(needed) or _holds(needed, index, low, high) for needed in needs):
        raise Unreadable("a term that is no number")


def _holds(needed: Needed, index: Any, low: Any, high: Any) -> bool:
    if not low.is_Integer:
        return False
    poly = needed.value.as_poly(index) if needed.must == "nonzero" else None
    if poly is not None and poly.domain.is_Exact:
        zeros = [root for root in poly.ground_roots() if root.is_Integer and root >= low]
        return all(high.is_number and bool(zero > high) for zero in zeros)
    if not high.is_Integer or high - low >= MAX_TERMS:
        return False
    terms = (needed.value.subs(index, n) for n in range(low, high + 1))
    if needed.must == "positive":
        return all(term.is_positive for term in terms)
    if needed.must == "count":
        return all(term.is_Integer and term >= 0 for term in terms)
    if needed.must == "nonzero":
        return all(term != 0 for term in terms)
    return all(not term.has(sp.zoo, sp.nan, sp.oo, -sp.oo) for term in terms)


def power_of(base: Any, exponent: Any) -> Any:
    if base.is_number and exponent.is_number:
        if abs(sp.N(exponent)) > _MAX_EXPONENT or (base == 0 and exponent < 0):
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


def log_to(base: Any, value: Any) -> Any:
    return sp.log(value, base)


def simplified(value: Any) -> Any:
    """A number's simplest form, by a way that ends."""
    if any(p.exp.is_Rational and p.exp.q > _MAX_ROOT for p in value.atoms(sp.Pow)):
        return value
    without_logs = value.xreplace({log: sp.Dummy() for log in value.atoms(sp.log)})
    factors = without_logs.atoms(sp.Rational) if value.has(sp.log) else set()
    if all(max(abs(n.p), n.q) <= _MAX_LOG_FACTOR for n in factors):
        # sinh(32/5) by a letter for its 32/5: SymPy writes out all 32 fifths of the angle.
        angles = {call.args[0] for call in value.atoms(HyperbolicFunction)}
        letters = {a: sp.Dummy(real=True) for a in angles if a.is_Rational and not a.is_Integer}
        simple = sp.simplify(value.xreplace(letters))
        return simple.xreplace({letter: angle for angle, letter in letters.items()})
    primes = sp.expand_log(value)  # ln 1000 as 3 ln 2 + 3 ln 5, so a ratio of logs still cancels
    ratio = sp.cancel(primes.xreplace({log: sp.Dummy() for log in primes.atoms(sp.log)}))
    return ratio if ratio.is_Rational else value
