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
"""

from __future__ import annotations

import re

from app.modules.chat.tex_arithmetic import evaluate, plain_arithmetic
from app.services.answer_fence import answer_header_and_value
from app.services.rounding_rule import RULE, Precision, number_latex

# Two values of one card: "x = 2 \text{ or } x = -3".
_OR = re.compile(r"\s*\\text\s*\{\s*or\s*\}\s*")
_APPROX = re.compile(r"\\approx(?![A-Za-z])|≈")
_PLAIN_NUMBER = re.compile(r"[-\u2212]?\s*\d+(?:\.\d+)?")
# Words or a unit in the value ("96\pi\,\mathrm{cm}^{3}"), or a list of several values: the
# value alone is not what the decimal would say.
_NOT_A_NUMBER = re.compile(r"\\(?:mathrm|text|textrm|rm|operatorname)(?![A-Za-z])|(?<!\{),(?!\})")
# A log of any number base, read by the change of base: "\log_{5} 20" is ln 20 / ln 5.
_LOG_BASE = re.compile(
    r"\\log\s*_\s*\{?\s*(?P<base>\d+(?:\.\d+)?)\s*\}?\s*"
    r"(?:\{(?P<braced>[^{}]+)\}|\\left\((?P<left>[^()]+)\\right\)|\((?P<round>[^()]+)\)"
    r"|(?P<bare>\d+(?:\.\d+)?))"
)


def _change_of_base(tex: str) -> str:
    def natural(match: re.Match[str]) -> str:
        argument = next(group for group in match.group("braced", "left", "round", "bare") if group)
        return rf"\frac{{\ln({argument})}}{{\ln({match['base']})}}"

    return _LOG_BASE.sub(natural, tex)


def _value(tex: str) -> float | None:
    plain = plain_arithmetic(_change_of_base(tex))
    return evaluate(plain) if plain is not None else None


def with_asked_decimals(body: str, precision: Precision) -> str:
    """``body`` with each exact value followed by its decimal in ``precision``, or as it
    was (the module docstring)."""
    if precision == RULE or precision.unrounded or precision.data:
        return body
    headers, value = answer_header_and_value(body)
    if not value or "\n" in value or _APPROX.search(value):
        return body
    shown: list[str] = []
    for alternative in _OR.split(value):
        exact = alternative.rpartition("=")[2].strip()
        if not exact or _PLAIN_NUMBER.fullmatch(exact) or _NOT_A_NUMBER.search(exact):
            return body
        number = _value(exact)
        if number is None:
            return body
        shown.append(rf"{alternative.strip()} \approx {number_latex(number, precision)}")
    card = r" \text{ or } ".join(shown)
    return "\n".join([*headers, card]) + ("\n" if body.endswith("\n") else "")
