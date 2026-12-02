"""A sum of money on a card is written to the cent.

The card rule (``card_numbers``) leaves money as written, to keep it to the cent. A model's
card was not always there: "What is it worth after 4 years?" had a card of 10440.125 USD,
and a sale price after tax one of 32.4 USD (maths QA round, 2026-12-02). An amount written
with one decimal place, or more than two, is now written to two, a 5 rounding up; a whole
amount stays whole (2700 birr), and so does one below ten cents, which two places would
show as next to nothing (a sheet of paper at 0.004 USD, ``rounding_rule.SMALL_BELOW``). A
price per thing (0.125 USD/pen) keeps its figures, and a checked card is its solver's.
"""

from __future__ import annotations

import re

from app.modules.chat.written_numbers import WRITTEN_NUMBER
from app.services.answer_check import Number, read_verified_value
from app.services.answer_fence import VERIFIED_ANSWER_MARKER, answer_header_and_value
from app.services.rounding_rule import PLACES, SMALL_BELOW
from app.services.school_rounding import format_places


def is_money(unit: str) -> bool:
    """``unit`` names a currency (USD, birr, €)."""
    from app.services.subjects.registry import MONEY

    return bool(unit) and MONEY.names_currency(unit)


def _to_the_cent(number: Number) -> bool:
    return number.places not in (None, 0, PLACES) and abs(number.value) >= SMALL_BELOW


# A price per thing or a rate ("0.125 USD/pen", "3.459 USD per gallon") keeps its figures: two
# unit prices to compare are no sums to round alike; nor does a power of ten.
_RATE = re.compile(r"/|\bper\b|\\(?:times|cdot)\s*10\s*\^", re.IGNORECASE)


# An amount after its currency's sign: "\\$32.4", "€7.125" (the sign before the number).
_BARE_MARK = "\u2063"  # stands in for a bare dollar sign while the amounts are read
_SIGNED_AMOUNT = re.compile(
    r"(?P<sign>\\\$|\u2063|[€£¥₹])[ \t]*(?P<amount>\d+\.\d+)"
    # The amount ends here: a trailing ellipsis said it goes on, and a rounding ends it.
    r"(?P<dots>[ \t]*(?:\\[lc]?dots(?![A-Za-z])|…|\.\.\.))?(?![\d.])"
    # Never an amount with a decimal comma ("€ 1.234,56"), nor one a scale word multiplies
    # ("\\$1.234 million", "\\$2.345k"): their digits are no cents.
    r"(?!,\d|\{,\}\d|[ \t]*(?:\\text\{[ \t]*)?(?:k|m|bn|thousand|million|billion)\b)"
)


# A dollar sign no backslash escapes, before an amount; and every unescaped "$" in a card.
_DOLLAR_SIGN = re.compile(r"(?<!\\)\$(?=[ \t]*\d)")
_MATH_DELIMITER = re.compile(r"(?<!\\)\$")


def _amount_to_the_cent(match: re.Match[str]) -> str:
    amount = match["amount"]
    places = len(amount.partition(".")[2])
    if (places == PLACES and not match["dots"]) or float(amount) < SMALL_BELOW:
        return match.group(0)
    return f"{match['sign']}{format_places(amount, PLACES)}"


def money_to_the_cent(body: str) -> str:
    """``body`` with each sum of money written to the cent, or as it was when the card is
    not money alone or is already to the cent."""
    headers, value = answer_header_and_value(body)
    # A checked card is its solver's, in the form it chose; only the model's own is held.
    if not value or "\n" in value or VERIFIED_ANSWER_MARKER in headers or _RATE.search(value):
        return body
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
    if not any(_to_the_cent(number) for number in read.numbers):
        return body
    pieces, at = [], 0
    for match, number in zip(written, read.numbers, strict=True):
        signed = match.group(0)[:1] in "-\u2212"  # the sign stays where the card wrote it
        amount = number.value if signed else abs(number.value)
        shown = format_places(amount, PLACES) if _to_the_cent(number) else None
        pieces += [value[at : match.start()], shown or match.group(0)]
        at = match.end()
    card = "".join([*pieces, value[at:]])
    return "\n".join([*headers, card]) + ("\n" if body.endswith("\n") else "")
