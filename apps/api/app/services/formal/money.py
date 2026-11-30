"""A sum of money in a written-down setup: its unit is the currency as the question writes it.

A model writes a price's unit as ``currency:<the currency as written>`` ("currency:$",
"currency:€", "currency:ETB", "currency:birr", "currency:₹"), never as a code it chose: the
server holds that mark to the question's own words, as it holds every number (each money
given's quote holds its mark; a setup names one currency, there is no exchange rate in a
school problem; the answer's currency is the givens'). No table of currency names: the
question's own mark is the currency, in any script. pint reads every such unit as the one
kind ``currency``, so a price never adds to a length.
"""

from __future__ import annotations

import unicodedata
from decimal import ROUND_HALF_UP, Decimal

PREFIX = "currency:"
UNIT = "currency"
_CENT = Decimal("0.01")


def currency_mark(unit: str) -> str | None:
    """The currency a ``currency:`` unit names ("$" of "currency:$"), else None."""
    text = unicodedata.normalize("NFKC", unit).strip()
    if not text.casefold().startswith(PREFIX):
        return None
    mark = text[len(PREFIX) :].strip()
    return mark or None


def as_pint(unit: str) -> str:
    """A ``currency:`` unit as pint reads it; any other unit as it is."""
    return UNIT if currency_mark(unit) is not None else unit


def money_latex(value: float, mark: str) -> str:
    """``value`` to the cent with its currency, as a card shows it: ``\\$4.00``, ``€36.00``,
    ``650.00\\ \\text{ETB}``. A sign goes before the amount; a code or a word after it."""
    cents = f"{Decimal(repr(value)).quantize(_CENT, rounding=ROUND_HALF_UP):f}"
    if mark == "$":
        return rf"\${cents}"
    if len(mark) == 1 and unicodedata.category(mark) == "Sc":
        return f"{mark}{cents}"
    return rf"{cents}\ \text{{{mark}}}"
