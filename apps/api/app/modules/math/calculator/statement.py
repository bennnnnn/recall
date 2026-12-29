"""Whether a comparison of numbers holds: ``2 < 3`` is true, ``4 \\ne 4`` is false."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import sympy as sp

from app.modules.math.calculator.numbers import simplified
from app.modules.math.calculator.reader import read_expression
from app.modules.math.calculator.worked_out import CalculatorAnswer
from app.services.solving import SolveServiceError

_COMPARES = re.compile(r"[<>]\s*=|[=<>]|\\(?:leq?|geq?|neq?)(?![A-Za-z])")
# Digits enough to tell two values apart that ``simplify`` could not prove equal.
_DIGITS = 40
_APART = sp.Rational(1, 10**25)

_HOLDS: dict[str, Callable[[int], bool]] = {
    "=": lambda sign: sign == 0,
    r"\ne": lambda sign: sign != 0,
    "<": lambda sign: sign < 0,
    ">": lambda sign: sign > 0,
    r"\le": lambda sign: sign <= 0,
    r"\ge": lambda sign: sign >= 0,
}
_WRITTEN = {"<=": r"\le", ">=": r"\ge", r"\leq": r"\le", r"\geq": r"\ge", r"\neq": r"\ne"}


def statement(latex: str) -> CalculatorAnswer | None:
    """True or false for numbers compared, each with the next (``1 < 2 < 3``); None for a draft
    that compares nothing, or has a letter to solve for."""
    sides, signs = split_sides(latex)
    if not signs:
        return None
    readings = [read_expression(side) for side in sides]
    if any(reading.has_unknown or reading.antiderivative for reading in readings):
        return None
    values = [reading.value for reading in readings]
    if any(not value.is_number or value.is_finite is False for value in values):
        return None
    pairs = zip(values, signs, values[1:], strict=False)
    holds = [_holds(left, sign, right) for left, sign, right in pairs]
    return CalculatorAnswer("true" if all(holds) else "false")


def split_sides(latex: str) -> tuple[list[str], list[str]]:
    """The sides and the signs between them; the ``n = 1`` under a sum is inside its braces."""
    sides, signs, start = [], [], 0
    for found in _COMPARES.finditer(latex):
        before = latex[: found.start()]
        if before.count("{") - before.count("\\{") != before.count("}") - before.count("\\}"):
            continue
        sides.append(latex[start : found.start()])
        sign = re.sub(r"\s", "", found[0])
        signs.append(_WRITTEN.get(sign, sign))
        start = found.end()
    return [*sides, latex[start:]], signs


def _holds(left: Any, sign: str, right: Any) -> bool:
    if sign not in ("=", r"\ne") and not (left.is_real and right.is_real):
        raise SolveServiceError("only real numbers have an order")
    return _HOLDS[sign](_difference(left, right))


def _difference(left: Any, right: Any) -> int:
    """-1, 0 or 1 as ``left`` is less than, equal to or more than ``right``; two complex
    numbers that differ are 1."""
    apart = left - right
    if apart.is_zero or simplified(apart).is_zero:
        return 0
    about = sp.N(apart, _DIGITS)
    if not about.is_number or not abs(about) > _APART:
        raise SolveServiceError("too close to tell apart")
    return -1 if about.is_real and about < 0 else 1
