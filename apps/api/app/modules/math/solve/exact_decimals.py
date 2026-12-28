"""Decimals worked as the fractions they are: in binary, ``0.1 + 0.2 - 0.3`` is 5.55 x 10^-17."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sympy import Float, Pow, Rational, evaluate, simplify

from app.modules.math.solve.real_reading import read_written

# A longer decimal is a value already worked out (the parser takes an absolute value at once),
# not one a person wrote.
_WRITTEN_DIGITS = 13
_PLACES = 12
# 1.0001^1000000 as a fraction has millions of digits: past this power decimals stay decimals.
_MAX_POWER = 400


def _written_fraction(value: Any) -> Any:
    digits = str(value).split("e")[0].replace(".", "").strip("-0")
    return Rational(str(value)) if len(digits) <= _WRITTEN_DIGITS else value


def exact_value(written: Any) -> Any:
    """An unevaluated expression's value with each decimal a fraction before anything is
    worked out, read over the real numbers (the cube root of -0.125 is -0.5)."""
    if any(
        abs(float(power.exp)) > _MAX_POWER
        for power in written.atoms(Pow)
        if power.exp.is_number and power.exp.is_real
    ):
        return simplify(read_written(written).doit())
    with evaluate(False):
        fractions = {value: _written_fraction(value) for value in written.atoms(Float)}
        written = written.xreplace(fractions)
    return simplify(read_written(written).doit())


def whole_decimal(value: Any) -> str | None:
    """A number a decimal of at most twelve places writes in full: 1/8 is 0.125, 1/3 is not."""
    if not value.is_Rational or 10**_PLACES % int(value.q):
        return None
    places = next(n for n in range(_PLACES + 1) if 10**n % int(value.q) == 0)
    return f"{Decimal(int(value * 10**places)).scaleb(-places):f}"
