"""Decimals worked as the fractions they are: in binary, ``0.1 + 0.2 - 0.3`` is 5.55 x 10^-17."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sympy import Float, Integer, Pow, Rational, evaluate, expand_log, log, simplify

from app.modules.math.solve.real_reading import read_written

# A longer decimal is a value already worked out (the parser takes an absolute value at once),
# not one a person wrote.
_WRITTEN_DIGITS = 13
_PLACES = 12
# 1.0001^1000000 as a fraction has millions of digits: past this power decimals stay decimals.
_MAX_POWER = 400
_MAX_DENOMINATOR = 10**6
_SAME = Rational(1, 10**30)
# Forty digits hold a number to thirty places only below this.
_LARGEST = 10**9


def _written_fraction(value: Any) -> Any:
    literal = str(value)
    mantissa, _, exponent = literal.partition("e")
    if exponent and abs(int(exponent)) > _MAX_POWER:
        return value
    digits = mantissa.replace(".", "").strip("-0")
    return Rational(literal) if len(digits) <= _WRITTEN_DIGITS else value


def _as_fractions(written: Any) -> Any:
    """The unevaluated expression with each decimal a fraction, read over the real numbers
    (the cube root of -0.125 is -0.5)."""
    return read_written(_fraction_operands(written)).doit()


def _fraction_operands(written: Any) -> Any:
    """Replace decimal literals only. Preserve symbolic roots until substitution."""
    powers = (power.exp for power in written.atoms(Pow))
    if any(exp.is_number and exp.is_real and abs(float(exp)) > _MAX_POWER for exp in powers):
        return written
    with evaluate(False):
        fractions = {value: _written_fraction(value) for value in written.atoms(Float)}
        return written.xreplace(fractions)


def parse_with_exact_decimals(expression: str, variables: list[str], *, real: bool = False) -> Any:
    """Keep written decimal coefficients exact before products and quotients combine.

    Run the normal parser and its size checks first. Only reread decimal input,
    preserving individual operands so a rounded quotient never becomes a premise.
    """
    from app.modules.math.solve.parse import parse_expression
    from app.modules.math.solve.work_lines import evaluated

    value = parse_expression(expression, variables, real=real)
    if "." not in expression or isinstance(value, tuple):
        return value
    written = parse_expression(expression, variables, real=real, evaluate=False)
    if not written.has(Float):
        return value
    return evaluated(_fraction_operands(written))


def _rational(value: Any) -> Any:
    """``value`` as the short fraction it equals to thirty places, or None: worked with
    digits, as simplifying ``log(0.373) + 900`` builds the number 0.373 x 10^900."""
    if value.is_Rational:
        return value
    if not value.is_finite or value.is_real is False or value.free_symbols or value.has(Float):
        return None
    if _cancels(value):
        return Integer(0)
    digits = value.evalf(40, maxn=200)
    if not digits.is_Float:
        return None
    exact = Rational(digits)
    near = exact.limit_denominator(_MAX_DENOMINATOR)
    # Not zero: it is only small (e^{-80.5}), as nothing in it cancels.
    return near if near and abs(exact) < _LARGEST and abs(exact - near) < _SAME else None


def _cancels(value: Any) -> bool:
    """A sum that comes to nothing beside its own terms, or a product with one in it."""
    if value.is_Mul:
        return any(_cancels(part) for part in value.args)
    if not value.is_Add:
        return bool(value.is_zero)
    largest = max(abs(term.evalf(15)) for term in value.args)
    return bool(abs(value.evalf(40, maxn=200)) < _SAME * largest)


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
