"""Decimals worked as the fractions they are: in binary, ``0.1 + 0.2 - 0.3`` is 5.55 x 10^-17."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sympy import Float, Pow, Rational, evaluate, expand_log, log, simplify

from app.modules.math.solve.real_reading import read_written

# A longer decimal is a value already worked out (the parser takes an absolute value at once),
# not one a person wrote.
_WRITTEN_DIGITS = 13
_PLACES = 12
# 1.0001^1000000 as a fraction has millions of digits: past this power decimals stay decimals.
_MAX_POWER = 400
_MAX_DENOMINATOR = 10**6
_SAME = Rational(1, 10**30)


def _written_fraction(value: Any) -> Any:
    digits = str(value).split("e")[0].replace(".", "").strip("-0")
    return Rational(str(value)) if len(digits) <= _WRITTEN_DIGITS else value


def _as_fractions(written: Any) -> Any:
    """The unevaluated expression with each decimal a fraction, read over the real numbers
    (the cube root of -0.125 is -0.5)."""
    powers = (power.exp for power in written.atoms(Pow))
    if any(exp.is_number and exp.is_real and abs(float(exp)) > _MAX_POWER for exp in powers):
        return read_written(written).doit()
    with evaluate(False):
        fractions = {value: _written_fraction(value) for value in written.atoms(Float)}
        written = written.xreplace(fractions)
    return read_written(written).doit()


def _rational(value: Any) -> Any:
    """``value`` as the short fraction it equals to thirty places, or None: worked with
    digits, as simplifying ``log(0.373) + 900`` builds the number 0.373 x 10^900."""
    if value.is_Rational:
        return value
    if not value.is_finite or value.is_real is False or value.free_symbols:
        return None
    digits = value.evalf(40, maxn=200)
    if not digits.is_Float:
        return None
    exact = Rational(digits)
    near = exact.limit_denominator(_MAX_DENOMINATOR)
    return near if abs(exact - near) < _SAME else None


def rational_value(written: Any) -> Any:
    """An unevaluated expression's value when it is a fraction, each decimal taken as the
    fraction it is; None when it is not one."""
    return _rational(_as_fractions(written))


def exact_value(written: Any) -> Any:
    """An unevaluated expression's value in roots, logs and fractions, never rounded."""
    fractions = _as_fractions(written)
    rational = _rational(fractions)
    if rational is not None:
        return rational
    return expand_log(fractions, force=True) if fractions.has(log) else simplify(fractions)


def whole_decimal(value: Any) -> str | None:
    """A number a decimal of at most twelve places writes in full: 1/8 is 0.125, 1/3 is not."""
    if not value.is_Rational or 10**_PLACES % int(value.q):
        return None
    places = next(n for n in range(_PLACES + 1) if 10**n % int(value.q) == 0)
    return f"{Decimal(int(value * 10**places)).scaleb(-places):f}"
