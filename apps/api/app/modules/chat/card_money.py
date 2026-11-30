"""A sum of money on an answer card is written to the cent: ``\\$4.00``, ``€36.00``.

The rule writes a card's numbers to two places (``card_numbers``) but leaves money as written,
since a sum of money is exact as written and never rounded as a measurement is. Left alone it
was ``€36`` beside ``\\$10.95`` (2026-11-30). Here its cents are written out, zeros kept, as
the rounding standard has money (owner, 2026-11-18): ``€36`` is ``€36.00``, ``\\$12.5`` is
``\\$12.50``. Nothing is rounded away: a price written to a fraction of a cent (``\\$3.459``
a litre) keeps its digits, and an amount with a scale word ("\\$1.5 million"), a digit group
(``1{,}200``) or a decimal comma is left as written.
"""

from __future__ import annotations

import re

from app.services.answer_fence import answer_header_and_value

_SIGN = r"[$€£¥₹₦]"
_UPRIGHT = r"\\(?:mathrm|text|textrm)\{"
_GAP = r"(?:\s|\\[,;: ]|~)*"
# The amount, whole or to one place; never part of a longer number or a digit group.
_AMOUNT = r"(?<![\d.,])(?<!\{,\})(?P<num>\d+(?:\.\d)?)(?![\d.,{])"
_SCALE = re.compile(
    rf"{_GAP}(?:{_UPRIGHT})?\s*(?:k|m|bn|thousand|million|billion|trillion)\b", re.IGNORECASE
)
# A sign before the amount: "\$4", "€36", "\mathrm{€}36", "\text{\$}4".
_SIGN_FIRST = re.compile(rf"(?:\\\$|{_UPRIGHT}\\?{_SIGN}\}}|{_SIGN}){_GAP}{_AMOUNT}")
# A sign, code or word after it: "36 €", "3.5\,\mathrm{dollars}", "36\ \text{ETB}".
_SIGN_AFTER = re.compile(
    rf"{_AMOUNT}{_GAP}(?:{_UPRIGHT})?\s*(?P<unit>\\?{_SIGN}|[A-Za-z]+)(?![A-Za-z])"
)


def _currency(unit: str) -> bool:
    from app.services.subjects.registry import MONEY

    return MONEY.names_currency(unit.lstrip("\\"))


def _to_cent(match: re.Match[str], value: str) -> str | None:
    """The amount ``match`` reads, to the cent, or None to leave it."""
    if _SCALE.match(value, match.end("num")):
        return None
    whole, _, places = match.group("num").partition(".")
    return f"{whole}.{places.ljust(2, '0')}"


def money_to_cent(body: str) -> str:
    """``body``, an answer card's, with each sum of money written to the cent."""
    headers, value = answer_header_and_value(body)
    if not value:
        return body
    changes: dict[tuple[int, int], str] = {}
    for match in _SIGN_FIRST.finditer(value):
        if (cents := _to_cent(match, value)) is not None:
            changes[match.span("num")] = cents
    for match in _SIGN_AFTER.finditer(value):
        if _currency(match.group("unit")) and (cents := _to_cent(match, value)) is not None:
            changes[match.span("num")] = cents
    if not changes:
        return body
    for (start, end), cents in sorted(changes.items(), reverse=True):
        value = value[:start] + cents + value[end:]
    return "\n".join([*headers, value]) + ("\n" if body.endswith("\n") else "")
