"""Exact numbers as a worked line writes them in TeX."""

from __future__ import annotations

from fractions import Fraction
from typing import SupportsFloat


def fraction_tex(value: Fraction) -> str:
    """``3``, or ``-\\frac{1}{2}``: a whole number as itself, else a fraction with its sign
    in front."""
    if value.denominator == 1:
        return str(value.numerator)
    sign = "-" if value < 0 else ""
    return rf"{sign}\frac{{{abs(value.numerator)}}}{{{value.denominator}}}"


def has_terminating_decimal(value: Fraction) -> bool:
    """The fraction's decimal ends (``3/8`` is 0.375): no prime but 2 and 5 divides its
    denominator."""
    denominator = value.denominator
    for prime in (2, 5):
        while denominator % prime == 0:
            denominator //= prime
    return denominator == 1


def short_number(value: SupportsFloat) -> str:
    """A number as a worked line writes it, in its shortest form: ``3``, ``0.25``, ``-2.5``."""
    return f"{float(value):g}"
