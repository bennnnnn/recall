"""A chemistry card's value to the precision its question asks.

A chemistry solver writes its card in its own notation ("O in Ca(NO₃)₂ = 58.50%"), which the
rule leaves as written (``card_numbers.plain_numbers``). A precision the question asks is the
student's, and that card dropped it: "to 3 s.f." still showed 58.50% (STEM live QA,
2026-12-17). The card's last value, one decimal number after its "=" and before its unit, is
written to the precision asked; only ever to fewer digits than the card holds (a card of 58.5
is no 58.50 to 4 s.f.), and never when the digits it drops are half its rounding step exactly, where a
value rounded twice could land on the other side.
"""

from __future__ import annotations

import re
from decimal import Decimal
from fractions import Fraction

from app.services.stem.answer_fence import CHEMISTRY_NOTATION_LINE, answer_header_and_value
from app.services.stem.rounding_rule import Precision, number_latex

# "= 58.50%", "= 1.4567 g", "= 0.250 mol/L": the value line's last value, a unit after it.
_LAST_VALUE = re.compile(r"(?<==)(\s*)(\d+\.\d+)(?=\s*(?:%\s*|[A-Za-zµΩ°/][^=\d]*)?$)")


def asked_of_chemistry_card(body: str, precision: Precision) -> str | None:
    """``body`` with its value to ``precision``; None for a card it leaves as written (the
    module docstring)."""
    headers, value = answer_header_and_value(body)
    if CHEMISTRY_NOTATION_LINE not in headers or "\n" in value:
        return None
    match = _LAST_VALUE.search(value)
    # Only figures or places asked round it: "give the exact value" or "don't round" never
    # takes the significant zeros of 35.00% (review of #3116).
    asked = precision.figures > 0 or precision.places >= 0
    if match is None or not asked or precision.unit or precision.power:
        return None
    written = match.group(2)
    exact = Fraction(Decimal(written))
    shown = number_latex(exact, precision)
    if "\\" in shown or len(shown.replace(".", "")) >= len(written.replace(".", "")):
        return None
    if abs(exact - Fraction(Decimal(shown))) * 2 == _step(Decimal(written), precision):
        return None
    line = f"{value[: match.start(2)]}{shown}{value[match.end(2) :]}"
    return "\n".join([*headers, line]) + ("\n" if body.endswith("\n") else "")


def _step(written: Decimal, precision: Precision) -> Fraction:
    """The step ``precision`` rounds ``written`` to: a hundredth for two places, ten for one
    figure of 35.00 (a tie there, 35.00 of 34.9987, is no 40%: review of #3116)."""
    if precision.figures > 0:
        return Fraction(10) ** (written.adjusted() - precision.figures + 1)
    return Fraction(1, 10 ** max(precision.places, 0))
