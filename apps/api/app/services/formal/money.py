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

import math
import unicodedata
from decimal import Decimal

from app.services.stem.rounding_rule import RULE, SMALL_BELOW, Precision, number_latex
from app.services.stem.school_rounding import minor_places, money_amount, sign_currency

PREFIX = "currency:"
UNIT = "currency"
# A price of a fraction of a cent (below ten cents) is written whole up to this many places
# ($0.004, $0.0125); from ten cents up a sum is written to the cent.
_MOST_PLACES = 6


def currency_mark(unit: str) -> str | None:
    """The currency a ``currency:`` unit names ("$" of "currency:$"), else None."""
    text = unicodedata.normalize("NFKC", unit).strip()
    if not text.casefold().startswith(PREFIX):
        return None
    mark = text[len(PREFIX) :].strip()
    return mark or None


# A currency written as a word inflects ("12 dollars", "a 20 dollar bill"; "рубль",
# "рублей"): its first letters name it. Signs and codes ("$", "ETB") are their whole mark.
_WORD_STEM = 4


def currency_key(mark: str) -> str:
    """A mark as one currency: "dollar" and "dollars" alike, "$" and "dollar" apart (the
    question's own mark is the currency; no table names one by another)."""
    folded = unicodedata.normalize("NFKC", mark).casefold().strip()
    return folded[:_WORD_STEM] if folded.isalpha() and len(folded) > _WORD_STEM else folded


def as_pint(unit: str) -> str:
    """A ``currency:`` unit as pint reads it; any other unit as it is."""
    return UNIT if currency_mark(unit) is not None else unit


def whole_cents(value: float) -> bool:
    """``value`` is a whole number of cents: $4, $10.95; never $0.004 or $35.714…"""
    cents = value * 100
    # An absolute part of a cent, never one that grows with the amount (10,440.125 is no
    # whole number of cents), and no finer than the float holds a large amount to.
    return abs(cents - round(cents)) <= max(1e-6, 8 * math.ulp(cents))


# What TeX reads as a command inside \text{}: a mark such as "R$" or "US$" is written out.
_TEX_SPECIAL = str.maketrans({char: f"\\{char}" for char in "$%#&_{}"})


def _places(value: float) -> int:
    """How many decimal places ``value`` is written to, whole ("0.004" has 3)."""
    exponent = Decimal(repr(value)).normalize().as_tuple().exponent
    return -exponent if isinstance(exponent, int) else _MOST_PLACES + 1


def money_latex(value: float, mark: str, *, precision: Precision = RULE) -> str:
    """``value`` in its currency as a card shows it: to the cent, thousands grouped
    (``\\$4.00``, ``€36.00``, ``\\$10{,}440.13``, ``650.00\\ \\text{ETB}``), with ≈ when that
    rounds it; below ten cents, a price of a fraction of a cent as it is ("A sheet of a $2
    pack of 500" is ``\\$0.004``, never ``\\$0.00``). A sign goes before the amount; a code
    or a word after it."""
    if precision != RULE:
        return _with_mark(number_latex(value, precision), mark)

    value = float(f"{value:.12g}")  # 2/500 is 0.004, not 0.004000000000000001
    currency = sign_currency(mark, value == round(value))
    places = minor_places(currency)  # 0 for yen, which has no cents
    if whole_cents(value) if places else value == round(value):
        amount, approx = money_amount(value, thousands="{,}", currency=currency), ""
    elif abs(value) >= SMALL_BELOW or not places:
        # To the cent, thousands grouped (owner, 2026-12-02): $10,440.125 is ≈ $10,440.13.
        amount, approx = money_amount(value, thousands="{,}", currency=currency), "\\approx "
    elif _places(value) <= _MOST_PLACES:
        amount, approx = f"{Decimal(repr(value)).normalize():f}", ""  # $0.004 as it is
    else:
        amount, approx = number_latex(value), "\\approx "
    return _with_mark(amount, mark, approx)


def _with_mark(amount: str, mark: str, approx: str = "") -> str:
    if mark == "$":
        return rf"{approx}\${amount}"
    if len(mark) == 1 and unicodedata.category(mark) == "Sc":
        return f"{approx}{mark}{amount}"
    return rf"{approx}{amount}\ \text{{{mark.translate(_TEX_SPECIAL)}}}"
