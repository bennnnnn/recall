"""A sum of money on a card is written to the cent.

The card rule (``card_numbers``) leaves money as written, to keep it to the cent. A model's
card was not always there: "What is it worth after 4 years?" had a card of 10440.125 USD,
and a sale price after tax one of 32.4 USD (maths QA round, 2026-12-02). An amount written
with one decimal place, or more than two, is now written to two, a 5 rounding up; a whole
amount stays whole (2700 birr), and so does one below ten cents, which two places would
show as next to nothing (a sheet of paper at 0.004 USD, ``rounding_rule.SMALL_BELOW``).
"""

from __future__ import annotations

from app.modules.chat.written_numbers import WRITTEN_NUMBER
from app.services.answer_check import Number, read_verified_value
from app.services.answer_fence import answer_header_and_value
from app.services.rounding_rule import PLACES, SMALL_BELOW
from app.services.school_rounding import format_places


def is_money(unit: str) -> bool:
    """``unit`` names a currency (USD, birr, €)."""
    from app.services.subjects.registry import MONEY

    return bool(unit) and MONEY.names_currency(unit)


def _to_the_cent(number: Number) -> bool:
    return number.places not in (None, 0, PLACES) and abs(number.value) >= SMALL_BELOW


def money_to_the_cent(body: str) -> str:
    """``body`` with each sum of money written to the cent, or as it was when the card is
    not money alone or is already to the cent."""
    headers, value = answer_header_and_value(body)
    if not value or "\n" in value:
        return body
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
