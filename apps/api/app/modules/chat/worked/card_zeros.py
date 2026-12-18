"""A card the rule leaves as written keeps the zeros its working wrote.

"Using pKw = 14.00, find the pH" of a pOH of 3.20 was worked to ``pH = 10.80`` and carded
``pH = 10.8`` (STEM QA, 2026-12-17): the rule leaves a pH as written (``card_numbers``: its
places are its concentration's figures), so the model's dropped zero stood, a place the data
carry and the working shows. Such a card, of one number the working's last line reached
exactly, written to fewer places, takes the working's places. Never more places than any
value of the question is written to (a working of "pH = 3.000" from a question's 1.0e-3 M
keeps its card of 3.00), and never another value: only zeros are added.

Only a card the rule leaves as written; one it writes again (``card_numbers``) has its places
by the rule, a precision asked included, and a sum of money is written to the cent. A card the
question asks a precision of keeps it: "find the pH to one decimal place" stays 10.8 under a
working of 10.80 (review of #3109).
"""

from __future__ import annotations

import re
from collections.abc import Callable

from app.modules.chat.money_cards import is_money
from app.modules.chat.worked.card_walk import answer_cards
from app.modules.chat.worked.card_working import worked_value
from app.modules.chat.written_numbers import WRITTEN_NUMBER
from app.services.stem.answer_check import read_verified_value
from app.services.stem.answer_fence import UNCHECKED_ANSWER_MARKER, answer_header_and_value
from app.services.stem.rounding_rule import RULE, Precision, asked_precision, for_card, without_form
from app.services.stem.school_rounding import format_places

# A decimal the question writes: "14.00", "3.20" (a decimal comma's too: "9,00").
_QUESTION_DECIMAL = re.compile(r"(?<![\d.,])(\d+)[.,](\d+)(?!\d|[.,]\d)")


# What a question that asks no precision reads as.
_UNASKED = (RULE, Precision(data=True))


def _question_places(question: str) -> int:
    """The most places any value of the question carries: its decimals, and for a value below
    one its significant digits, its leading zeros none (0.0010 M carries two, so a pH from it
    is 3.00, never its working's 3.000; review of #3109, round 2)."""
    return max(
        (
            len(decimals.lstrip("0")) if whole.strip("0") == "" else len(decimals)
            for whole, decimals in _QUESTION_DECIMAL.findall(question)
        ),
        default=0,
    )


def working_zeros(text: str, question: str, written_again: Callable[[str], object]) -> str:
    """``text`` with each card the rule left as written showing its working's zeros (the
    module docstring). ``written_again``: what the rule writes a card's numbers again from,
    None for a card it leaves as written (``card_numbers.plain_numbers``)."""
    most = _question_places(question)
    if most == 0:
        return text
    asked = asked_precision(question)
    changes: list[tuple[int, int, str]] = []
    for card in answer_cards(text):
        fence = card.fence
        body = card.body(text)
        if written_again(body) is not None:
            continue
        if without_form(for_card(asked, answer_header_and_value(body)[1])) not in _UNASKED:
            continue  # its precision is the one asked
        shown = _with_zeros(body, text[card.since_card : fence.start], most)
        if shown is not None:
            changes.append((fence.body_start, fence.body_end, shown))
    for start, end, body in reversed(changes):
        text = text[:start] + body + text[end:]
    return text


def _with_zeros(body: str, above: str, most: int) -> str | None:
    headers, value = answer_header_and_value(body)
    if UNCHECKED_ANSWER_MARKER not in headers or not value or "\n" in value:
        return None
    read = read_verified_value(body)
    written = list(WRITTEN_NUMBER.finditer(value))
    if read is None or len(read.numbers) != 1 or len(written) != 1:
        return None
    card, worked = read.numbers[0], worked_value(above)
    if card.places is None or worked is None or worked.places is None or is_money(card.unit):
        return None
    if worked.value != card.value or worked.unit != card.unit or worked.places <= card.places:
        return None
    places = min(worked.places, most)
    if places <= card.places or "," in written[0].group("number"):
        return None
    number = written[0]
    digits = format_places(abs(card.value), places)
    shown = value[: number.start("number")] + digits + value[number.end("number") :]
    return "\n".join([*headers, shown]) + ("\n" if body.endswith("\n") else "")
