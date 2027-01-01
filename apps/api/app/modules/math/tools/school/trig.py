"""Trigonometry extractor and verified block: interval equations, angles and expressions."""

from __future__ import annotations

import re
from dataclasses import replace
from decimal import Decimal
from typing import Any

from app.core.config import Settings
from app.modules.math import match as mtm
from app.modules.math.function_names import TRIG
from app.modules.math.schemas import MathIntent
from app.modules.math.solve import school_ops as math_school
from app.modules.math.solve.declines import sympy_decline
from app.modules.math.tools.canonical import finish_with_answer
from app.modules.math.tools.expr_rewrite import math_expr_or_none
from app.modules.math.tools.school.coordinate import extract_sas_area, sas_area_block
from app.modules.math.tools.school.teaching import _attach_picture
from app.modules.math.tools.school.trig_degrees import degree_call, degree_expression_intent
from app.modules.math.tools.school.trig_equations import bounded_equation_block
from app.modules.math.tools.school.trig_said import TRIG_NAME, says_more_than
from app.services.solving import VerifiedMathBlock
from app.services.stem.workout import Workout, math_line, render_workout
from app.services.text.number_text import DECIMAL, DECIMAL_LITERAL, SIGNED_DECIMAL

# The keypad's trig row: sin, cos, tan and their reciprocals sec, csc, cot.
_TRIG_FUNCS = (
    "sine", "cosine", "tangent", "secant", "cosecant", "cotangent",
    "sin", "cos", "tan", "sec", "csc", "cot",
)  # fmt: skip
_TRIG_CANON = {
    "sine": "sin",
    "cosine": "cos",
    "tangent": "tan",
    "secant": "sec",
    "cosecant": "csc",
    "cotangent": "cot",
}
_TRIG_PREFIXES = (
    "find the exact value of",
    "find exact value of",
    "exact value of",
    "what is",
    "what's",
    "whats",
    "evaluate",
    "compute",
    "calculate",
    "find",
    "the value of",
    "please",
    "can you",
    "could you",
)


_BOUNDED_DEGREE_DOMAIN = re.compile(
    rf"\bfor\s+({SIGNED_DECIMAL})\s*(?:degrees?|deg|°)?\s*(<=|<|≤)\s*"
    rf"([a-zA-Z])\s*(<=|<|≤)\s*({SIGNED_DECIMAL})\s*(?:degrees?|deg|°)"
    rf"(?=\s|[.?!]|$)",
    re.IGNORECASE,
)
# Each run of space is read once (possessive): "on", a run of spaces and the space either
# side of an optional "*" took cubic time.
_RADIAN_BOUND = (
    rf"[+-]?{DECIMAL}?\s*+\*?\s*+(?:pi|π)"
    rf"|{SIGNED_DECIMAL}"
)
_BOUNDED_RADIAN_DOMAIN = re.compile(
    rf"\b(?:for|on)\s++({_RADIAN_BOUND})\s*+(<=|<|≤)\s*+"
    rf"([a-zA-Z])\s*+(<=|<|≤)\s*+({_RADIAN_BOUND})(?=\s|[.?!]|$)",
    re.IGNORECASE,
)


# The interval in words: "between 0 and 360", "from 0° to 360 degrees", "between 0 and 2pi".
# Each run of space is read once (possessive), as in ``_BOUNDED_RADIAN_DOMAIN``.
_DEGREE_MARK = r"(?:\s*+(?:degrees?|deg|°|radians?|rad))?"
_RADIANS_SAID = re.compile(r"\brad(?:ians?)?\b", re.IGNORECASE)
_DEGREES_SAID = re.compile(r"°|\bdeg(?:rees?)?\b", re.IGNORECASE)
# Unmarked bounds: degrees from a quarter turn up, radians up to a full turn (2π ≈ 6.28).
_FULL_TURN_RADIANS = 6.3
_LOOSE_DOMAIN = re.compile(
    rf"\b(?:between|from)\s++({_RADIAN_BOUND}){_DEGREE_MARK}\s++(?:and|to)\s++"
    rf"({_RADIAN_BOUND}){_DEGREE_MARK}(?=\s|[.,;?!]|$)",
    re.IGNORECASE,
)


def _loose_domain_intent(cleaned: str) -> MathIntent | None:
    """A trig equation and its interval in words: "tan x = 3 solve it between 0 and 360 pls".
    Read as a closed interval; a solution at an end declines (``loose_bounds``)."""
    domain = _LOOSE_DOMAIN.search(cleaned)
    if domain is None:
        return None
    from app.modules.math import solve as math_solve

    pairs = math_solve.try_extract_equations_from_text(_without(cleaned, domain))
    if len(pairs) != 1:
        return None
    lhs, rhs = pairs[0]
    variables = math_solve.guess_variables(f"{lhs} {rhs}")
    # The equation itself is trig: "using subtraction, between 0 and 200" holds a "sin".
    if len(variables) != 1 or _TRIG_CALL.search(f"{lhs} {rhs}") is None:
        return None
    bounds = _ordered(domain.group(0), _bound(domain.group(1)), _bound(domain.group(2)))
    if bounds is None:
        return None
    lower, upper = bounds
    unit = _loose_unit(domain.group(0), lower, upper)
    rest = _without(cleaned, domain)
    if (unit == "degree" and _RADIANS_SAID.search(rest)) or (
        unit == "radian" and _DEGREES_SAID.search(rest)
    ):
        # "between 0 and 360, answer in radians": the unit asked is not the interval's.
        return None
    if unit is None or says_more_than(cleaned, (domain.group(0),)):
        return None
    return MathIntent(
        kind="trig",
        school_op=f"bounded_{unit}_equation",
        lhs=lhs,
        rhs=rhs,
        variable=variables[0],
        comparator="<=",
        comparator_upper="<=",
        loose_bounds=True,
        integral_lower=lower,
        integral_upper=upper,
        operation="solve",
    )


# A trig function applied in an equation: "2sin(x)", "tan x"; never "using" or "sinh".
_TRIG_CALL = re.compile(TRIG_NAME, re.IGNORECASE)


def _bound(text: str) -> str:
    """A bound as SymPy reads it: "2pi" and "2π" are 2*pi."""
    return re.sub(r"(?<=\d)\s*(?=(?:pi|π)\b)", "*", text.replace("π", "pi"))


def _ordered(said: str, lower: str, upper: str) -> tuple[str, str] | None:
    """The bounds low to high: "between 360 and 0" is either order in English; "from 360
    to 0" runs backwards and declines (review of #2784)."""
    from app.modules.math import solve as math_solve

    with sympy_decline() as declined:
        low, high = (float(math_solve.parse_expression(bound, [])) for bound in (lower, upper))
    if declined:
        return None
    if low <= high:
        return lower, upper
    return (upper, lower) if said.lower().startswith("between") else None


def _loose_unit(said: str, lower: str, upper: str) -> str | None:
    """The unit of bounds in words: as the words say it, else degrees from 90 up and
    radians up to a full turn; None between ("between 0 and 45" is either), and None when
    the marks disagree ("between 0° and 2pi", "0° to 360 radians")."""
    pi_bound = any("pi" in bound.lower() for bound in (lower, upper))
    radians, degrees = _RADIANS_SAID.search(said), _DEGREES_SAID.search(said)
    if (radians or pi_bound) and degrees:
        return None
    if radians:
        return "radian"
    if degrees or _unmarked_degree_bounds(lower, upper):
        return "degree"
    if pi_bound:
        return "radian"
    try:
        top = max(abs(float(lower)), abs(float(upper)))
    except ValueError:
        return None
    return "radian" if top <= _FULL_TURN_RADIANS else None


def _unmarked_degree_bounds(lower: str, upper: str) -> bool:
    """``0 <= x <= 360`` with no degree sign: a bound of 90 or more without pi is degrees.

    No school question asks for the solutions up to 360 radians.
    """
    if any(mark in bound.lower() for bound in (lower, upper) for mark in ("pi", "π")):
        return False
    try:
        return max(abs(float(lower)), abs(float(upper))) >= 90
    except ValueError:
        return False


def _without(text: str, domain: re.Match[str]) -> str:
    """``text`` without its interval clause, whatever word opens it: "tan x = 3 on 0 <= x <
    2pi" read its right side as "3 on 0" and stamped x = 0, π (review of #2784)."""
    return f"{text[: domain.start()]} {text[domain.end() :]}".strip()


def _bounded_degree_intent(cleaned: str) -> MathIntent | None:
    """One trig equation on a degree interval ("for 0 <= x <= 360 degrees")."""
    domain = _BOUNDED_DEGREE_DOMAIN.search(cleaned)
    if domain is None or not any(name in cleaned.lower() for name in TRIG):
        return None
    from app.modules.math import solve as math_solve

    pairs = math_solve.try_extract_equations_from_text(_without(cleaned, domain))
    if len(pairs) != 1:
        return None
    lhs, rhs = pairs[0]
    return MathIntent(
        kind="trig",
        school_op="bounded_degree_equation",
        lhs=lhs,
        rhs=rhs,
        variable=domain.group(3),
        comparator="<=" if domain.group(2) in {"<=", "≤"} else "<",
        comparator_upper="<=" if domain.group(4) in {"<=", "≤"} else "<",
        integral_lower=domain.group(1),
        integral_upper=domain.group(5),
        operation="solve",
    )


def _bounded_radian_intent(cleaned: str) -> MathIntent | None:
    """One trig equation on a radian interval ("on 0 <= x < 2pi"); an unmarked interval
    that reads as degrees is solved in degrees."""
    radian_domain = _BOUNDED_RADIAN_DOMAIN.search(cleaned)
    if radian_domain is None or not any(
        name in cleaned.lower() for name in ("sin", "cos", "tan", "sec", "csc", "cot")
    ):
        return None
    from app.modules.math import solve as math_solve

    variable = radian_domain.group(3)
    pairs = math_solve.try_extract_equations_from_text(_without(cleaned, radian_domain))
    if len(pairs) == 1:
        lhs, rhs = pairs[0]
    elif "sec" in cleaned.lower() and "undefined" in cleaned.lower():
        lhs, rhs = f"cos({variable})", "0"
    else:
        lhs = rhs = ""
    if not (lhs and rhs):
        return None
    bounds = (radian_domain.group(1), radian_domain.group(5))
    return MathIntent(
        kind="trig",
        school_op=(
            "bounded_degree_equation"
            if _unmarked_degree_bounds(*bounds)
            else "bounded_radian_equation"
        ),
        lhs=lhs,
        rhs=rhs,
        variable=variable,
        comparator="<=" if radian_domain.group(2) in {"<=", "≤"} else "<",
        comparator_upper=("<=" if radian_domain.group(4) in {"<=", "≤"} else "<"),
        integral_lower=_bound(radian_domain.group(1)),
        integral_upper=_bound(radian_domain.group(5)),
        operation="solve",
    )


def _whole_expression_intent(cleaned: str) -> MathIntent | None:
    """The whole request as one expression: degree calls, or two or more calls on pi."""
    expression = cleaned.strip().rstrip(".?!")
    for prefix in _TRIG_PREFIXES:
        if expression.lower().startswith(prefix + " "):
            expression = expression[len(prefix) :].lstrip()
            break
    degrees = degree_expression_intent(expression)
    if degrees is not None:
        return degrees
    # The same complete-expression path for exact radian inputs. Degree calls
    # are handled above because their unit must be converted explicitly;
    # ``pi``/``π`` already denotes radians and needs no per-call special case.
    radian_expression = expression.replace("π", "pi")
    trig_call_count = sum(
        len(re.findall(rf"\b{name}\s*\(", radian_expression, re.IGNORECASE)) for name in _TRIG_FUNCS
    )
    if trig_call_count >= 2 and re.search(r"\bpi\b", radian_expression, re.IGNORECASE):
        parsed = math_expr_or_none(radian_expression)
        if parsed is not None:
            return MathIntent(
                kind="trig",
                school_op="expression",
                expr=parsed,
                operation="solve",
            )
    return None


def _called_function(cleaned: str) -> tuple[str, int] | None:
    """The one trig function the request asks about and where it starts, with nothing but
    a question cue before it; None for identities and the law of sines."""
    lower = cleaned.lower()
    padded = f" {lower} "
    func = None
    for name in _TRIG_FUNCS:
        if (
            padded.startswith(f" {name}(")
            or padded.startswith(f" {name} ")
            or f" {name}(" in padded
            or f" {name} " in padded
        ):
            func = name
            break
    if func is None:
        return None
    if "identity" in lower or "law of sines" in lower or "law of cosines" in lower:
        # SSS already covers law of cosines; law of sines needs more sides/angles
        # than we parse here — leave identities to the LLM.
        if "law of sines" in lower:
            return None
        if "identity" in lower:
            return None
    idx = lower.find(func)
    prefix = lower[:idx].strip()
    while prefix:
        for cue in _TRIG_PREFIXES:
            if prefix == cue or prefix.startswith(cue + " "):
                prefix = prefix[len(cue) :].strip()
                break
        else:
            break
    if prefix:
        return None
    return func, idx


def _call_argument(rest: str) -> tuple[str, str | None] | None:
    """The angle after the function name and its unit ("degrees", "radians" or None);
    None when anything follows the call."""
    # "sin of 30 degrees" / "sine of 30" — English, not sin(30).
    if rest.lower().startswith("of"):
        rest = rest[2:].lstrip()
    if rest.startswith("("):
        depth = 0
        close = None
        for i, char in enumerate(rest):
            depth += (char == "(") - (char == ")")
            if depth == 0:
                close = i
                break
        if close is None:
            return None
        suffix = rest[close + 1 :].strip()
        if suffix and suffix.lower() not in {
            "degrees",
            "degree",
            "deg",
            "radians",
            "radian",
            "rad",
            "°",
        }:
            # Do not certify the first call after dropping +cos(...) etc.
            return None
        rest = (rest[1:close] + " " + suffix).strip()
    angle_unit = None
    for unit in ("degrees", "degree", "deg", "radians", "radian", "rad", "°"):
        if rest.lower().endswith(unit):
            angle_unit = "degrees" if unit in {"degrees", "degree", "deg", "°"} else "radians"
            rest = rest[: -len(unit)].strip()
            break
    return rest, angle_unit


def _single_call_intent(cleaned: str) -> MathIntent | None:
    """One trig function of one angle: ``sin 30``, ``cos(pi/3)``, ``tan of 45 degrees``."""
    called = _called_function(cleaned)
    if called is None:
        return None
    func, idx = called
    rest = cleaned[idx + len(func) :].strip().rstrip(".?!")
    argument = _call_argument(rest)
    if argument is None:
        return None
    rest, angle_unit = argument
    if "°" in rest:  # "sin(30° + 15°)": a mark left inside, never converted twice
        return None
    arg = math_expr_or_none(rest)
    if arg is None:
        return None
    canon = _TRIG_CANON.get(func, func)
    numeric = DECIMAL_LITERAL.fullmatch(arg)
    if angle_unit == "degrees" or (angle_unit is None and numeric is not None):
        # Keep the established school shorthand sin 30 = sin(30 degrees).
        return MathIntent(
            kind="trig",
            school_op=canon,
            degree_literal=arg if numeric is not None else None,
            expr=degree_call(canon, arg),
            operation="solve",
        )
    if angle_unit is None and "pi" not in arg and arg != "e":
        return None
    return MathIntent(
        kind="trig",
        school_op=canon,
        expr=f"{canon}({arg})",
        operation="solve",
    )


def _extract_trig_intent(cleaned: str) -> MathIntent | None:
    sas = extract_sas_area(cleaned)
    if sas is not None:
        return sas
    for bounded_reader in (_bounded_degree_intent, _bounded_radian_intent):
        bounded = bounded_reader(cleaned)
        if bounded is not None:
            return bounded
    if mtm.has_equation(cleaned):
        return _loose_domain_intent(cleaned)
    if mtm.calc_op(cleaned) is not None:
        return None
    whole = _whole_expression_intent(cleaned)
    if whole is not None:
        return whole
    return _single_call_intent(cleaned)


def _verified_block_trig(
    intent: MathIntent, settings: Settings, lines: list[str]
) -> VerifiedMathBlock | None:
    if (
        intent.school_op in {"bounded_degree_equation", "bounded_radian_equation"}
        and intent.lhs
        and intent.rhs
        and intent.integral_lower is not None
        and intent.integral_upper is not None
    ):
        return bounded_equation_block(
            intent,
            lines,
            lhs_text=intent.lhs,
            rhs_text=intent.rhs,
            lower=intent.integral_lower,
            upper=intent.integral_upper,
        )
    if (
        intent.school_op == "sas_area"
        and intent.percent_base is not None
        and intent.percent_rate is not None
        and intent.point_x is not None
    ):
        return sas_area_block(intent, lines)
    degrees = intent.degree_literal
    if degrees is not None and (
        len(degrees) > settings.math_max_expr_length or not DECIMAL_LITERAL.fullmatch(degrees)
    ):
        return None
    if degrees is None and intent.percent_base is not None:
        degrees = str(intent.percent_base)
    if intent.school_op and degrees is not None:
        return _angle_value_block(intent, intent.school_op, Decimal(degrees), lines)
    if intent.expr:
        value = math_school.trig_expr_value(intent.expr)
        answer = math_school.defined_value_latex(value)
        lines.append(f"Result: {answer}")
        return _trig_answer(lines, answer, value)
    return None


def _trig_answer(lines: list[str], answer: str, value: Any) -> VerifiedMathBlock:
    """Keep the canonical exact form, but don't just repeat an unevaluated call on Send."""
    from sympy import latex
    from sympy.functions.elementary.trigonometric import TrigonometricFunction

    from app.modules.math.calculator.worked_out import number_line

    block = finish_with_answer(lines, answer)
    if not value.has(TrigonometricFunction):
        return block
    # The canonical formatter already shortened a long exact call. Keep its
    # guarded digits, especially close to a pole, and flag the rounding.
    if answer != latex(value):
        return replace(block, display_answer=rf"\approx {answer}")
    if value.is_real:
        with sympy_decline():
            shown = number_line(value)
            if shown and shown.startswith("= "):
                return replace(block, display_answer=shown.removeprefix("= "))
    return block


def _angle_value_block(
    intent: MathIntent, op: str, degrees: Decimal, lines: list[str]
) -> VerifiedMathBlock:
    """``sin 30°``: the exact value, on the unit circle or by the angle-sum identity."""
    value = math_school.trig_degree_value(op, degrees)
    answer = math_school.defined_value_latex(value)
    exact = "exact" in (intent._request_text or "").lower()
    if exact and intent.expr:
        from sympy import latex, simplify, together

        from app.modules.math import solve as math_solve

        answer = latex(together(simplify(math_solve.parse_expression(intent.expr, []))))
    integral = degrees == degrees.to_integral_value()
    written = str(int(degrees)) if integral else format(degrees, "f")
    lines.append(f"{op}({written}°) = {answer}")
    block = (
        finish_with_answer(lines, answer)
        if exact and intent.expr
        else _trig_answer(lines, answer, value)
    )
    if op in {"sin", "cos", "tan"} and integral:
        from app.modules.math.solve.teaching_algebra import standard_degrees, unit_circle_spec

        angle = int(degrees)
        if standard_degrees(angle) is not None and abs(angle) <= 360:
            circle = unit_circle_spec(angle, answer)
            fields = (
                {"sin": circle.sine, "cos": circle.cosine, "tan": circle.tangent} if circle else {}
            )
            if circle is not None and fields.get(op) == answer:
                return _attach_picture(block, circle, intent, direct=True)
    if op in {"sin", "cos"} and integral:
        identity = _angle_sum_identity(block, op, int(degrees), answer)
        if identity is not None:
            return identity
    return block


def _angle_sum_identity(
    block: VerifiedMathBlock, op: str, degrees: float, answer: str
) -> VerifiedMathBlock | None:
    """``sin 75° = sin(45° + 30°)``, worked by the angle-sum identity over two standard angles."""
    from sympy import cos, latex, pi, simplify, sin

    angle = int(degrees)
    standards = (-90, -60, -45, -30, 30, 45, 60, 90)
    pair = next(
        ((first, second) for first in standards for second in standards if first + second == angle),
        None,
    )
    if pair is not None:
        first, second = pair
        trig = cos if op == "cos" else sin
        sign = "-" if op == "cos" else "+"
        left_first = "cos" if op == "cos" else "sin"
        left_second = "cos"
        right_first = "sin" if op == "cos" else "cos"
        right_second = "sin"
        complementary = sin if op == "cos" else cos
        components = (
            trig(first * pi / 180),
            cos(second * pi / 180),
            complementary(first * pi / 180),
            sin(second * pi / 180),
        )
        signed_second = (
            simplify(components[0] * components[1] - components[2] * components[3])
            if op == "cos"
            else simplify(components[0] * components[1] + components[2] * components[3])
        )
        direct = render_workout(
            Workout(
                given=(math_line(f"{angle}^\\circ = {first}^\\circ + {second}^\\circ"),),
                find=(math_line(f"\\{op}({angle}^\\circ)"),),
                formula=(
                    math_line(
                        f"\\{op}(A + B) = \\{left_first} A\\,\\{left_second} B "
                        f"{sign} \\{right_first} A\\,\\{right_second} B",
                        "Angle-sum identity",
                    ),
                ),
                # One short value per line stays readable on a narrow phone.
                substitution=(
                    math_line(f"\\{left_first}({first}^\\circ)={latex(components[0])}"),
                    math_line(f"\\{left_second}({second}^\\circ)={latex(components[1])}"),
                    math_line(f"\\{right_first}({first}^\\circ)={latex(components[2])}"),
                    math_line(f"\\{right_second}({second}^\\circ)={latex(components[3])}"),
                    math_line(f"\\{op}({angle}^\\circ) = {latex(signed_second)}"),
                ),
            ),
            answer,
        )
        return replace(block, direct_reply=direct)
    return None
