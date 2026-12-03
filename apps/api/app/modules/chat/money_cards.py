"""A sum of money on a card is written to the cent, its thousands grouped.

The card rule (``card_numbers``) leaves money as written, to keep it to the cent. A model's
card was not always there: "What is it worth after 4 years?" had a card of 10440.125 USD,
and a sale price after tax one of 32.4 USD (maths QA round, 2026-12-02). Every amount is
now written by the one money writer (``school_rounding.money_amount``; owner, 2026-12-02):
to the cent, a 5 rounding up, thousands grouped (10{,}440.13 USD, 2{,}700.00 birr, 32.40
USD). One below ten cents keeps its figures, which two places would show as next to
nothing (a sheet of paper at 0.004 USD, ``rounding_rule.SMALL_BELOW``); a price per thing
(0.125 USD/pen) keeps its figures, and a checked card is its solver's.
"""

from __future__ import annotations

import re

from app.modules.chat.written_numbers import WRITTEN_NUMBER
from app.services.stem.answer_check import Number, read_verified_value
from app.services.stem.answer_fence import VERIFIED_ANSWER_MARKER, answer_header_and_value
from app.services.stem.rounding_rule import SMALL_BELOW
from app.services.stem.school_rounding import money_amount, sign_currency


def is_money(unit: str) -> bool:
    """``unit`` names a currency (USD, birr, €)."""
    from app.services.subjects.registry import MONEY

    return bool(unit) and MONEY.names_currency(unit)


# A TeX card's thousands mark (``{,}``, the money writer's), a comma or a thin space.
_GROUP = re.compile(r"\{,\}|\\,|,")


def _shown(amount: float, written: str, currency: str = "") -> str:
    """``amount`` as the money writer shows it, or ``written`` below ten cents, a price of a
    fraction of a cent (0.004 and 4 \\times 10^{-3} keep their figures). ``currency``: its code,
    sign or name (yen is written whole)."""
    if abs(amount) < SMALL_BELOW:
        return written
    return money_amount(amount, thousands="{,}", currency=currency)


# A currency's minor unit: a count of cents is no sum to write to the cent (45 cents).
_MINOR_UNIT = re.compile(r"cents?|pence|penny|pennies|¢", re.IGNORECASE)


def _to_the_cent(number: Number) -> bool:
    return number.places is not None


# A price per thing or a rate ("0.125 USD/pen", "3.459 USD per gallon") keeps its figures: two
# unit prices to compare are no sums to round alike; nor does a power of ten.
_RATE = re.compile(r"/|\bper\b|(?:\\(?:times|cdot)|[\u00d7\u00b7])\s*10\s*\^", re.IGNORECASE)


# An amount after its currency's sign: "\\$32.4", "€7.125" (the sign before the number).
_BARE_MARK = "\u2063"  # stands in for a bare dollar sign while the amounts are read
_SIGNED_AMOUNT = re.compile(
    r"(?P<sign>\\\$|\u2063|[€£¥₹])[ \t]*"
    r"(?P<amount>\d{1,3}(?:(?:\{,\}|\\,|,)\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    # The amount ends here: a trailing ellipsis said it goes on, and a rounding ends it.
    r"(?P<dots>[ \t]*(?:\\[lc]?dots(?![A-Za-z])|…|\.\.\.))?(?![\d.A-Za-z])"
    # Never an amount with a decimal comma ("€3,50", "€ 1.234,56"), nor one a scale word
    # multiplies ("\\$1.234 million", "\\$3\\,\\mathrm{M}", "\\$7 \\text{ trillion}", "2
    # millones"): their digits are no cents. A letter after it is a coefficient (\\$2x).
    r"(?!,\d|\{,\}\d|[ \t~]*(?:\\[,;! ][ \t~]*)?(?:\\(?:text|mathrm|textrm)\{[ \t]*)?"
    r"(?i:k|m|b|bn|tn|thousands?|millions?|billions?|trillions?|mil\w*|milh\w*|lakhs?|crores?)"
    r"(?![A-Za-z]))"
)


# An amount that multiplies a letter: a cost formula ("C(x) = \\$2x + \\$15"), no sum.
_COEFFICIENT = re.compile(r"(?:\\\$|\$|[€£¥₹])[ \t]*\d+(?:\.\d+)?[ \t]*[A-Za-z](?![A-Za-z])")


# A dollar sign no backslash escapes, before an amount; and every unescaped "$" in a card.
_DOLLAR_SIGN = re.compile(r"(?<!\\)\$(?=[ \t]*\d)")
_MATH_DELIMITER = re.compile(r"(?<!\\)\$")


def _amount_to_the_cent(match: re.Match[str]) -> str:
    amount = _GROUP.sub("", match["amount"])
    if abs(float(amount)) < SMALL_BELOW:
        return match.group(0)  # a price of a fraction of a cent, its "…" kept
    currency = sign_currency(match["sign"], "." not in amount)
    return f"{match['sign']}{_shown(float(amount), amount, currency)}"


def money_to_the_cent(body: str) -> str:
    """``body`` with each sum of money written to the cent, or as it was when the card is
    not money alone or is already to the cent."""
    headers, value = answer_header_and_value(body)
    # A checked card is its solver's, in the form it chose; only the model's own is held.
    if not value or "\n" in value or VERIFIED_ANSWER_MARKER in headers or _RATE.search(value):
        return body
    if _COEFFICIENT.search(value):
        return body  # a formula's card is left as written
    bare = _DOLLAR_SIGN.search(value) is not None and len(_MATH_DELIMITER.findall(value)) % 2
    if bare:
        # "T = $43.2": one bare dollar is the currency's sign, no maths delimiter; it is read
        # as an escaped one, and put back bare, the card's own "\\$" left as it was.
        value = _DOLLAR_SIGN.sub(_BARE_MARK, value)
    if _SIGNED_AMOUNT.search(value):
        card = _SIGNED_AMOUNT.sub(_amount_to_the_cent, value).replace(_BARE_MARK, "$")
        if card == value.replace(_BARE_MARK, "$"):
            return body
        return "\n".join([*headers, card]) + ("\n" if body.endswith("\n") else "")
    read = read_verified_value(body)
    written = list(WRITTEN_NUMBER.finditer(value))
    if read is None or not read.numbers or len(written) != len(read.numbers):
        return body
    if not all(is_money(number.unit) for number in read.numbers):
        return body
    if any(_MINOR_UNIT.fullmatch(number.unit.strip()) for number in read.numbers):
        return body
    if not any(_to_the_cent(number) for number in read.numbers):
        return body
    pieces, at = [], 0
    for match, number in zip(written, read.numbers, strict=True):
        signed = match.group(0)[:1] in "-\u2212"  # the sign stays where the card wrote it
        amount = number.value if signed else abs(number.value)
        shown = _shown(float(amount), match.group(0), number.unit) if _to_the_cent(number) else None
        pieces += [value[at : match.start()], shown or match.group(0)]
        at = match.end()
    card = "".join([*pieces, value[at:]])
    return "\n".join([*headers, card]) + ("\n" if body.endswith("\n") else "")
