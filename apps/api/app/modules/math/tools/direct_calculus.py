"""Whole-query guards for completed calculus answers; no solving here."""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial

from app.modules.math.match import calc_op
from app.modules.math.schemas import MathIntent
from app.modules.math.solve.declines import sympy_decline
from app.modules.math.tools.expr_rewrite import math_expr_or_none
from app.modules.math.tools.extract import extract_math_intent
from app.modules.math.tools.extractors.calculus_variable import implied_variable
from app.modules.math.tools.request_text import _split_response_instruction_sentence
from app.services.stem.function_names import MATH_FUNCTION_NAMES
from app.services.text.number_text import bounded_decimal
from app.services.text.text_match import parens_balanced

_NUMBER = bounded_decimal(12)
# ``pi``, ``2pi``, ``pi/2`` and ``e`` are exact bounds, as common as numbers.
_CONSTANT_POINT = r"-?(?:[0-9]{1,3}\s*+\*?\s*+)?(?:pi|π)(?:\s*+/\s*+[0-9]{1,3})?|-?e"
_POINT = rf"(?:{_NUMBER}|-?(?:infinity|inf|oo)|{_CONSTANT_POINT})"
_INTEGER = r"[+-]?[0-9]{1,12}"
_WRT = re.compile(r"(.+) (?:with respect to|wrt) ([a-zA-Z])", re.IGNORECASE)
_AT_POINT = re.compile(rf"(.+) at ([a-zA-Z])\s*=\s*({_NUMBER})", re.IGNORECASE)
_INTEGRAL = re.compile(rf"(.+) from ({_POINT}) to ({_POINT})", re.IGNORECASE)
_INTEGRAL_BOUNDS_FIRST = re.compile(
    rf"(?:improper )?integral from ({_POINT}) to ({_POINT}) of (.+)", re.IGNORECASE
)
# Each run of space is read once (possessive) and the integrand ends on a mark: a lazy
# integrand beside \s* and \s+ took cubic time on "∫[0,1]" and a run of spaces.
_UNICODE_INTEGRAL = re.compile(
    rf"∫\s*+\[\s*+({_POINT})\s*+,\s*+({_POINT})\s*+\]\s*+(.*?\S)(?:\s++d\s*+([A-Za-z]))?",
    re.IGNORECASE,
)
_LEIBNIZ_DERIVATIVE = re.compile(
    r"d\^?(\d+)([a-zA-Z])/d([a-zA-Z])\^?(\d+)\s+(?:if\s+)?\2\s*=\s*(.+)",
    re.IGNORECASE,
)
_LIMIT = re.compile(
    rf"(.+) as ([a-zA-Z]) (?:approaches|goes to|tends to) ({_POINT})"
    r"(?: from (?:the )?(left|right))?",
    re.IGNORECASE,
)
# "limit as x approaches 2 of (x^2-4)/(x-2)": the point named before the expression.
_LIMIT_POINT_FIRST = re.compile(
    rf"limit as ([a-zA-Z]) (?:approaches|goes to|tends to) ({_POINT})"
    r"(?: from (?:the )?(left|right))? of (.+)",
    re.IGNORECASE,
)
_SUM = re.compile(
    rf"(.+) from ([a-zA-Z])\s*=\s*({_INTEGER}) to ({_INTEGER}|infinity|inf|oo)",
    re.IGNORECASE,
)
# From a line's start, as ``_MACLAURIN``.
_TAYLOR = re.compile(
    rf"(?<![^\n])(.+) at ({_NUMBER}) (?:order|degree) ([0-9]{{1,3}})", re.IGNORECASE
)
# From a line's start: from any later character the search read the rest of the line again
# (quadratic, the regex scan of 2026-12-14), and the line's start finds every match it would.
_MACLAURIN = re.compile(r"(?<![^\n])(.+) (?:order|degree) ([0-9]{1,3})", re.IGNORECASE)
_FUNCTIONS = MATH_FUNCTION_NAMES | {"pi"}
_ORDERS = {
    "derivative of ": 1,
    "first derivative of ": 1,
    "second derivative of ": 2,
    "2nd derivative of ": 2,
    "third derivative of ": 3,
    "3rd derivative of ": 3,
    "differentiate ": 1,
}


def _expression(raw: str) -> str | None:
    """Reject prose and qualifiers before the existing expression normalizer."""
    if not raw or any(
        not (char.isascii() and (char.isalnum() or char in " +-*/^().|")) for char in raw
    ):
        return None
    if not parens_balanced(raw):
        return None
    for word in re.findall(r"[A-Za-z]+", raw):
        if len(word) != 1 and word not in _FUNCTIONS:
            return None
    return math_expr_or_none(raw)


def _compact(value: str) -> str:
    return "".join(value.split()).replace("^", "**")


def _point(value: str | None) -> str | float | None:
    if value is None:
        return None
    if value.lower() in {"infinity", "inf", "oo", "-infinity", "-inf", "-oo"}:
        return "-oo" if value.startswith("-") else "oo"
    try:
        return float(value)
    except ValueError:
        pass
    if re.fullmatch(_CONSTANT_POINT, value.strip(), re.IGNORECASE) is None:
        return None
    from app.modules.math.solve.parse import parse_expression

    with sympy_decline():
        return float(parse_expression(value.replace("π", "pi"), []))
    return None


def _matches_expression(actual: MathIntent, raw: str) -> bool:
    expected = _expression(raw)
    return expected is not None and _compact(actual.expr or "") == _compact(expected)


def _variable(expr: str, explicit: str | None) -> str | None:
    """The extractor's own reading of the variable, so the two agree on what was asked."""
    return explicit if explicit is not None else implied_variable(expr)


def _limit_request(request: str, actual: MathIntent) -> bool:
    """``limit of f as x approaches a`` or ``limit as x approaches a of f``, read whole."""
    point_first = _LIMIT_POINT_FIRST.fullmatch(request)
    match = _LIMIT.fullmatch(request[len("limit of ") :])
    if point_first:
        variable, point, side, expr = point_first.groups()
    elif match:
        expr, variable, point, side = match.groups()
    else:
        return False
    return bool(
        actual.kind == "limit"
        and _matches_expression(actual, expr)
        and actual.variable == variable
        and _point(actual.limit_point) == _point(point)
        and actual.limit_direction
        == {"left": "-", "right": "+", None: "+-"}[side.lower() if side else None]
    )


def _unicode_integral_request(request: str, actual: MathIntent) -> bool | None:
    """``∫[a,b] f dx``: the bounds, integrand and variable all agree with the extractor."""
    unicode_integral = _UNICODE_INTEGRAL.fullmatch(request)
    if not unicode_integral:
        return None
    low, high, expr, explicit_variable = unicode_integral.groups()
    variable = explicit_variable or _variable(expr, None)
    return bool(
        actual.kind == "calculus"
        and actual.operation == "integrate"
        and _matches_expression(actual, expr)
        and actual.variable == variable
        and _point(actual.integral_lower) == _point(low)
        and _point(actual.integral_upper) == _point(high)
    )


def _derivative_request(request: str, actual: MathIntent) -> bool | None:
    """``derivative of f``, ``second derivative of y = f wrt x`` or ``... at x = a``."""
    lower = request.lower()
    for prefix, order in _ORDERS.items():
        if not lower.startswith(prefix):
            continue
        expr = request[len(prefix) :]
        assignment = re.fullmatch(r"[a-zA-Z]\s*=\s*(.+)", expr)
        if assignment:
            expr = assignment[1]
        wrt = _WRT.fullmatch(expr)
        expr, variable = (wrt[1], wrt[2]) if wrt else (expr, None)
        at_point = _AT_POINT.fullmatch(expr)
        point: str | None = None
        if at_point:
            expr, variable, point = at_point[1], at_point[2], at_point[3]
        return (
            actual.kind == "calculus"
            and actual.operation == "differentiate"
            and actual.derivative_order == order
            and _matches_expression(actual, expr)
            and actual.variable == _variable(expr, variable)
            and (
                (point is None and actual.evaluation_point is None)
                or (
                    point is not None
                    and actual.evaluation_point is not None
                    and _point(point) == _point(actual.evaluation_point)
                )
            )
        )
    return None


def _partial_request(request: str, actual: MathIntent) -> bool | None:
    """``partial derivative of f with respect to x``."""
    if not request.lower().startswith("partial derivative of "):
        return None
    match = _WRT.fullmatch(request[len("partial derivative of ") :])
    return bool(
        match
        and actual.kind == "calculus"
        and actual.operation == "partial"
        and actual.variable == match[2]
        and _matches_expression(actual, match[1])
    )


def _leibniz_request(request: str, actual: MathIntent) -> bool | None:
    """``d^2y/dx^2 if y = f``: the same order on top and below."""
    leibniz = _LEIBNIZ_DERIVATIVE.fullmatch(request)
    if not leibniz:
        return None
    order = int(leibniz[1])
    return bool(
        order == int(leibniz[4])
        and actual.kind == "calculus"
        and actual.operation == "differentiate"
        and actual.derivative_order == order
        and actual.variable == leibniz[3]
        and _matches_expression(actual, leibniz[5])
    )


def _integral_request(request: str, actual: MathIntent, *, answer: str | None) -> bool | None:
    """``integrate f``, ``(in)definite integral of f from a to b dx``, read whole."""
    lower = request.lower()
    for prefix in (
        "integrate ",
        "integral of ",
        "definite integral of ",
        "indefinite integral of ",
    ):
        if not lower.startswith(prefix):
            continue
        expr = request[len(prefix) :]
        bounds = _INTEGRAL.fullmatch(expr)
        if bounds:
            expr, low, high = bounds[1], bounds[2], bounds[3]
        else:
            low = high = None
        if (prefix == "definite integral of " and bounds is None) or (
            prefix == "indefinite integral of " and bounds is not None
        ):
            return False
        if answer is not None and r"\infty" in answer:
            return False
        wrt = _WRT.fullmatch(expr)
        expr, variable = (wrt[1], wrt[2]) if wrt else (expr, None)
        differential = re.fullmatch(r"(.+) d\s*([a-zA-Z])", expr)
        if differential:
            if variable is not None:
                return False
            expr, variable = differential[1], differential[2]
        return (
            actual.kind == "calculus"
            and actual.operation == "integrate"
            and _matches_expression(actual, expr)
            and actual.variable == _variable(expr, variable)
            and (
                actual.integral_lower is None
                if low is None
                else _point(actual.integral_lower) == _point(low)
            )
            and (
                actual.integral_upper is None
                if high is None
                else _point(actual.integral_upper) == _point(high)
            )
        )
    return None


def _bounds_first_integral_request(request: str, actual: MathIntent) -> bool | None:
    """``integral from a to b of f dx``: the bounds named before the integrand."""
    bounds_first = _INTEGRAL_BOUNDS_FIRST.fullmatch(request)
    if not bounds_first:
        return None
    low, high, expr = bounds_first[1], bounds_first[2], bounds_first[3]
    differential = re.fullmatch(r"(.+) d\s*([a-zA-Z])", expr)
    variable = None
    if differential:
        expr, variable = differential[1], differential[2]
    return bool(
        actual.kind == "calculus"
        and actual.operation == "integrate"
        and _matches_expression(actual, expr)
        and actual.variable == _variable(expr, variable)
        and _point(actual.integral_lower) == _point(low)
        and _point(actual.integral_upper) == _point(high)
    )


def _limit_shaped_request(request: str, actual: MathIntent) -> bool | None:
    """A request that opens ``limit of`` or ``limit as``."""
    if not request.lower().startswith(("limit of ", "limit as ")):
        return None
    return _limit_request(request, actual)


def _sum_request(request: str, actual: MathIntent, *, answer: str | None) -> bool | None:
    """``sum of f from n = a to b``: a series with its index and both ends."""
    lower = request.lower()
    for prefix in ("sum of ", "sum "):
        if not lower.startswith(prefix):
            continue
        match = _SUM.fullmatch(request[len(prefix) :])
        # Infinite limits have a value in the extended reals, but an infinite
        # series answer needs its divergence explained rather than a bare sum.
        if answer is not None and r"\infty" in answer:
            return False
        return bool(
            match
            and actual.kind == "series"
            and _matches_expression(actual, match[1])
            and actual.variable == match[2]
            and _point(actual.series_start) == _point(match[3])
            and _point(actual.series_end) == _point(match[4])
        )
    return None


def _series_request(request: str, actual: MathIntent) -> bool | None:
    """``taylor series of f at a order n`` or ``maclaurin series of f order n``."""
    lower = request.lower()
    for prefix, pattern in (("taylor series of ", _TAYLOR), ("maclaurin series of ", _MACLAURIN)):
        if not lower.startswith(prefix):
            continue
        match = pattern.fullmatch(request[len(prefix) :])
        if match is None:
            return False
        center, taylor_order = (
            (match[2], match[3]) if prefix.startswith("taylor") else ("0", match[2])
        )
        return (
            actual.kind == "calculus"
            and actual.operation == "taylor"
            and actual.variable == "x"
            and _matches_expression(actual, match[1])
            and _point(actual.limit_point) == _point(center)
            and actual.taylor_n == int(taylor_order)
        )
    return None


def _names_calculus(request: str) -> bool:
    """Whether the request names a calculus operation at all."""
    lower = request.lower()
    recognized = calc_op(request) in {
        "differentiate",
        "derivative",
        "integrate",
        "integral",
        "partial",
        "taylor",
    }
    recognized = recognized or any(
        word in lower.split() for word in ("limit", "sum", "series", "maclaurin")
    )
    return recognized or bool(re.search(r"\bd\^?\d+[a-zA-Z]/d[a-zA-Z]\^?\d+\b", request))


def _calculation_text(request: str) -> str:
    """The calculation alone: no trailing presentation ask, no "please", "find the"."""
    # The extractor already distinguishes the calculation from a trailing
    # presentation request ("Show the substitution", "State the domain").
    # Apply the same boundary to the strict whole-query guard. Without this,
    # a complete verified worked solution was discarded solely because the
    # learner explicitly asked to see its working.
    request = _split_response_instruction_sentence(request).rstrip(".?").rstrip()
    if request.lower().startswith("please "):
        request = request[7:]
    for prefix in (
        "find ",
        "calculate ",
        "compute ",
        "evaluate ",
        "determine ",
        "what is ",
        "what's ",
    ):
        if request.lower().startswith(prefix):
            request = request[len(prefix) :]
            break
    if request.lower().startswith("the "):
        request = request[4:]
    return request


def calculus_direct_request(text: str, *, answer: str | None = None) -> bool | None:
    """None is another family; False blocks partial asks from generic fallback.

    The complete expression and every operation parameter must agree with the
    existing extractor. Domains, evaluation points, and extra asks cannot be
    dropped through its trailing-clause cleanup.
    """
    if len(text) > 1000:
        return False
    request = " ".join(text.split()).replace("\u2212", "-")
    if not _names_calculus(request):
        return None
    request = _calculation_text(request)
    actual = extract_math_intent(text)
    if actual is None:
        # The math extractor declined the complete request, so the direct
        # renderer must not reinterpret only a calculus-looking fragment.
        return False
    if actual.operation == "dsolve":
        return None
    readers: tuple[Callable[[str, MathIntent], bool | None], ...] = (
        _unicode_integral_request,
        _derivative_request,
        _partial_request,
        _leibniz_request,
        partial(_integral_request, answer=answer),
        _bounds_first_integral_request,
        _limit_shaped_request,
        partial(_sum_request, answer=answer),
        _series_request,
    )
    for reader in readers:
        verdict = reader(request, actual)
        if verdict is not None:
            return verdict
    return False
