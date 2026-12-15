"""A card in exact form shows the decimal the question asks for.

"Solve 2x^2 + 3x - 4 = 0 … Give your answers to 2 decimal places" got a checked card of
``x = \\frac{\\sqrt{41}}{4} - \\frac{3}{4} or …`` and "Solve 5^x = 20. Give your answer to 3
decimal places" one of ``x = \\log_{5} 20``: right, and not what was asked (maths QA round,
2026-12-02). The card rule (``card_numbers``) rounds the numbers a card writes and leaves an
expression as written, so a precision asked of an exact value was never shown. Now each
value of such a card keeps its exact form, whoever wrote it, and is followed by its decimal
in the precision asked: ``x = \\frac{\\sqrt{41}}{4} - \\frac{3}{4} \\approx 0.85``. A card
that already gives a decimal, writes a plain number, or holds anything but numbers (a unit,
a letter) is left alone, and nothing changes when no precision is asked.

A card that gives its exact value and a decimal already (``\\sqrt{7} \\approx 2.65``, the
card rule's two places) gets the decimal worked again from the exact value in the precision
asked: 2.6 to one place and 2.646 to three, never 2.65 rounded again to 2.7 or padded to
2.650 (review, #2697).
"""

from __future__ import annotations

import re

from app.modules.chat.worked.tex_arithmetic import change_of_base, evaluate, plain_arithmetic
from app.services.stem.answer_fence import answer_header_and_value
from app.services.stem.rounding_rule import RULE, Precision, number_latex, without_form

# Two values of one card: "x = 2 \text{ or } x = -3".
# Blanks from where their run opens (quadratic from each blank of a long run, the regex scan of
# 2026-12-14).
_OR = re.compile(r"(?:(?<!\s)\s*|(?<=\s)(?!\s))\\text\s*\{\s*or\s*\}\s*")
_APPROX = re.compile(r"\\approx(?![A-Za-z])|≈")
_PLAIN_NUMBER = re.compile(r"[-\u2212]?\s*\d+(?:\.\d+)?")
# The decimal after an exact value's ≈, and what follows it (a unit): "2.65\ \mathrm{cm}".
_DECIMAL_AND_REST = re.compile(
    r"\s*(?P<number>[-\u2212]?\d+(?:\.\d+)?)(?P<rest>(?:\\[ ,;]|\s|\\mathrm\{[^{}]*\}|\^\{?\d\}?|\\circ)*)"
)
# Words or a unit in the value ("96\pi\,\mathrm{cm}^{3}"), or a list of several values: the
# value alone is not what the decimal would say.
_NOT_A_NUMBER = re.compile(
    r"\\(?:mathrm|text|textrm|rm|operatorname)(?![A-Za-z])|(?<!\{),(?!\})"
    # A power of ten ("1.5 \times 10^{3}") is a number already written, never exact.
    r"|\\(?:times|cdot)\s*10\s*\^"
)


def _value(tex: str) -> float | None:
    plain = plain_arithmetic(change_of_base(tex))
    return evaluate(plain) if plain is not None else None


def with_asked_decimals(body: str, precision: Precision) -> str:
    """``body`` with each exact value followed by its decimal in ``precision``, or as it
    was (the module docstring)."""
    if without_form(precision) == RULE or precision.unrounded or precision.data:
        return body
    headers, value = answer_header_and_value(body)
    if not value or "\n" in value:
        return body
    if _APPROX.search(value):
        again = _decimals_again(value, precision)
        if again is None or again == value:
            return body
        return "\n".join([*headers, again]) + ("\n" if body.endswith("\n") else "")
    shown: list[str] = []
    for alternative in _OR.split(value):
        exact = alternative.rpartition("=")[2].strip()
        # A list of values or a unit anywhere in it: the card is left as written.
        if not exact or _NOT_A_NUMBER.search(alternative):
            return body
        number = None if _PLAIN_NUMBER.fullmatch(exact) else _value(exact)
        decimal = number_latex(number, precision) if number is not None else ""
        if number is None or (float(decimal.split(" ")[0]) == 0 and number != 0):
            # A plain root, or one the precision would show as no figure (1/1000 is no
            # 0.00): kept as written beside the others ("x = 1/3 ≈ 0.33 or x = 1").
            shown.append(alternative.strip())
            continue
        shown.append(rf"{alternative.strip()} \approx {decimal}")
    if all(_APPROX.search(part) is None for part in shown):
        return body
    card = r" \text{ or } ".join(shown)
    return "\n".join([*headers, card]) + ("\n" if body.endswith("\n") else "")


def _decimals_again(value: str, precision: Precision) -> str | None:
    """Each ``exact ≈ decimal`` of ``value`` with the decimal worked again from the exact value
    in ``precision``; None when any alternative is not that (a decimal alone, a unit in the
    exact part, a value the precision shows as no figure)."""
    shown: list[str] = []
    for alternative in _OR.split(value):
        parts = _APPROX.split(alternative)
        if len(parts) != 2:
            return None
        left, right = parts
        exact = left.rpartition("=")[2].strip()
        decimal = _DECIMAL_AND_REST.fullmatch(right)
        if not exact or decimal is None or _NOT_A_NUMBER.search(left):
            return None
        if _PLAIN_NUMBER.fullmatch(exact):
            return None
        number = _value(exact)
        if number is None:
            return None
        worked = number_latex(number, precision)
        if float(worked.split(" ")[0]) == 0 and number != 0:
            return None
        shown.append(rf"{left.rstrip()} \approx {worked}{decimal.group('rest').rstrip()}")
    return r" \text{ or } ".join(shown)
