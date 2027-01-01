"""Closed list expressions, matching the calculator's list operations and 32-value limit."""

from __future__ import annotations

import re
from dataclasses import replace
from fractions import Fraction
from math import isqrt

from app.modules.math.schemas import MathIntent
from app.modules.math.tex_numbers import fraction_tex
from app.modules.math.tools.calculation_lesson import calculation_lesson
from app.modules.math.tools.canonical import finish_with_answer
from app.services.solving import VerifiedMathBlock
from app.services.stem.rounding_rule import number_latex

_CALL = re.compile(r"(?:\\operatorname\{([a-z]+)\}|([a-z]+))\s*\((.+)\)")
_RULES = {
    "mean": ("mean", r"\bar{x} = \frac{\sum_{i=1}^{n} x_i}{n}", "the average"),
    "sum": ("sum", r"S = x_1 + \cdots + x_n", "the total"),
    "count": ("count", r"n = \sum_{i=1}^{n}1", "the number of entries, including repeats"),
    "min": ("minimum", r"\min(x) = x_{(1)}", "the smallest value"),
    "max": ("maximum", r"\max(x) = x_{(n)}", "the largest value"),
    "median": ("median", r"M = x_{((n+1)/2)}", "the middle of the sorted data"),
    "variance": (
        "population variance",
        r"\sigma^2 = \frac{\sum (x_i-\mu)^2}{n}",
        "the average squared distance from the mean",
    ),
    "stdev": (
        "population standard deviation",
        r"\sigma = \sqrt{\frac{\sum (x_i-\mu)^2}{n}}",
        "the square root of the population variance",
    ),
}


def list_intent(text: str) -> MathIntent | None:
    if len(text) > 1000:
        return None
    call = text.strip()
    if call.startswith("$") and call.endswith("$"):
        call = call[1:-1].strip()
    match = _CALL.fullmatch(call)
    if not match or (match[1] or match[2]) not in _RULES:
        return None
    intent = MathIntent(
        kind="statistics", school_op="calculator_list", expr=call, operation="solve"
    )
    intent._request_text = text.strip()
    return intent


def _number(text: str) -> Fraction | None:
    from app.modules.math.calculator.numbers import surely
    from app.modules.math.calculator.reader import read_expression
    from app.modules.math.solve.declines import sympy_decline

    text = text.strip()
    if not text or len(text) > 100:
        return None
    # Read whole numeric data directly, including trailing dots and exponents.
    # Bound it before Fraction builds any powers of ten. Expressions still
    # go through the calculator, which declines ambiguous uses of Euler's e.
    literal = text.replace("\u2212", "-")
    if re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?", literal):
        return Fraction(literal)

    with sympy_decline() as declined:
        reading = read_expression(text)
    if declined:
        return None
    value = reading.value
    if (
        reading.has_unknown
        or reading.antiderivative
        or not value.is_Rational
        or not all(map(surely, reading.needs))
    ):
        return None
    return Fraction(int(value.p), int(value.q))


def _answer(value: Fraction, *, root: bool = False) -> str:
    if root:
        num, den = isqrt(value.numerator), isqrt(value.denominator)
        if num * num != value.numerator or den * den != value.denominator:
            return rf"\sqrt{{{fraction_tex(value)}}} \approx {number_latex(float(value) ** 0.5)}"
        value = Fraction(num, den)
    if value.denominator == 1:
        return str(value)
    decimal = number_latex(value)
    if "\\" not in decimal and Fraction(decimal) == value:
        return decimal
    return rf"{fraction_tex(value)} \approx {decimal}"


def _sum(values: list[Fraction]) -> str:
    return " + ".join(map(fraction_tex, values)).replace(" + -", " - ")


def _quotient(top: str, n: int) -> str:
    return rf"\frac{{{top}}}{{{n}}}"


def _lesson(fn: str, data: list[Fraction]) -> tuple[str, str]:
    n = len(data)
    name, rule, description = _RULES[fn]
    steps: list[str] = []
    left = rule.split(" = ")[0]
    given = rf"$x = ({', '.join(map(fraction_tex, data))})$ and $n = {n}$"
    if fn in {"min", "max", "median"}:
        if fn in {"min", "max"}:
            left = rf"\{fn}({', '.join(map(fraction_tex, data))})"
        data = sorted(data)
        given = rf"the sorted values ${', '.join(map(fraction_tex, data))}$ with $n = {n}$"
    if fn in {"sum", "count"}:
        terms = data if fn == "sum" else [Fraction(1)] * n
        result = sum(terms, Fraction())
        row = _sum(terms)
    elif fn == "mean" or (fn == "median" and n % 2 == 0):
        if fn == "median":
            rule = r"M = \frac{x_{(n/2)}+x_{(n/2+1)}}{2}"
            data = data[n // 2 - 1 : n // 2 + 1]
        total = sum(data, Fraction())
        result = total / len(data)
        row = _quotient(_sum(data), len(data))
        steps.append("= " + _quotient(fraction_tex(total), len(data)))
    elif fn in {"min", "max", "median"}:
        index = {"min": 0, "max": n - 1, "median": n // 2}[fn]
        result = data[index]
        row = rf"x_{{({index + 1})}}"
    else:
        mean = sum(data, Fraction()) / n
        squares = [(x - mean) ** 2 for x in data]
        total = sum(squares, Fraction())
        result = total / n
        given = rf"$n = {n}$ and $\mu = {_quotient(_sum(data), n)} = {fraction_tex(mean)}$"

        def spread(top: str) -> str:
            q = _quotient(top, n)
            return rf"\sqrt{{{q}}}" if fn == "stdev" else q

        differences = " + ".join(rf"({fraction_tex(x)} - {fraction_tex(mean)})^2" for x in data)
        row = spread(differences.replace(" - -", " + "))
        steps.extend(["= " + spread(_sum(squares)), "= " + spread(fraction_tex(total))])
    answer = _answer(result, root=fn == "stdev")
    meaning = f"This gives {description}."
    if "\\" not in answer:
        meaning = f"The {name} is **{answer}**. This is {description}."
    if fn == "mean" and "\\" not in answer:
        meaning = f"Sharing the total equally gives **{answer}** for each entry."
    lesson = calculation_lesson(
        name=name,
        rule=rule,
        substitute=given,
        substituted=f"{left} = {row}",
        steps=steps,
        answer=answer,
        meaning=meaning,
    )
    return answer, lesson


def list_block(intent: MathIntent, lines: list[str]) -> VerifiedMathBlock | None:
    match = _CALL.fullmatch(intent.expr or "")
    if not match or (fn := match[1] or match[2]) not in _RULES:
        return None
    # Unwrap one data list. Keep grouping within entries intact and let empty
    # entries fail the same validation as any other incomplete expression.
    data = match[3].strip()
    if data and (data[0], data[-1]) in {("[", "]"), ("{", "}"), ("(", ")")}:
        inner = data[1:-1]
        if data[0] not in inner and data[-1] not in inner and re.search("[,;]", inner):
            data = inner
    entries = re.split("[,;]", data)
    if not 1 <= len(entries) <= 32:
        return None
    values: list[Fraction] = []
    for entry in entries:
        number = _number(entry)
        if number is None or max(abs(number.numerator), number.denominator) > 10**16:
            return None
        values.append(number)
    answer, lesson = _lesson(fn, values)
    lines.append(f"{fn} of {', '.join(map(str, values))}")
    return replace(finish_with_answer(lines, answer), direct_reply=lesson)
