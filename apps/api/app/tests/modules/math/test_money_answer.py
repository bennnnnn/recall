"""A sum of money a school formula works out shows as money (2026-11-30).

"3 pencils cost $1.20, how much do 10 cost?" was a checked card of ``4``: the result of a
formula is the kind of the input it scales, and that input was written in dollars. "How many
pencils can I buy for $4?" was a checked 1.6, the proportion read the wrong way round.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.math.money_answer import as_money, written_currency
from app.services.subjects.dispatch import build_subject_augmentation

_SETTINGS = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)


async def _verified(text: str) -> Any:  # a VerifiedMathBlock or None
    return (await build_subject_augmentation(text, _SETTINGS)).verified


@pytest.mark.parametrize(
    ("text", "value", "currency"),
    [
        ("3 pencils cost $1.20, how much do 10 cost?", 1.2, "$"),
        ("3 pencils cost \\$1.20", 1.2, "$"),
        ("a book costs €12", 12, "€"),
        ("4 kg of sugar cost 260 ETB", 260, "ETB"),
        ("4 kg of sugar cost ETB 260", 260, "ETB"),
        ("3 pens cost 4.50 birr", 4.5, "birr"),
        ("3 pens cost 12 dollars", 12, "$"),
        ("a 2,400 shillings jacket", 2400, "shillings"),
        # Not money: a count, a weight in pounds, a number written plain.
        ("3 pencils cost $1.20", 3, None),
        ("the parcel weighs 12 pounds", 12, None),
        ("if 3 kg of rice cost 12", 12, None),
        # One amount in two currencies says neither.
        ("pay $5 or 5 €", 5, None),
    ],
)
def test_the_currency_a_message_writes_an_amount_in(
    text: str, value: float, currency: str | None
) -> None:
    assert written_currency(text, value) == currency


@pytest.mark.parametrize(
    ("value", "currency", "shown"),
    [
        ("4", "$", r"\$4.00"),
        ("10.5", "€", "€10.50"),
        ("650", "ETB", r"650.00\ \text{ETB}"),
        ("0.514285714", "$", r"\$0.51"),
        ("2.345", "£", "£2.35"),
    ],
)
def test_a_sum_of_money_is_shown_to_the_cent(value: str, currency: str, shown: str) -> None:
    assert as_money(Decimal(value), currency) == shown


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("3 pencils cost $1.20, how much do 10 cost?", r"\$4.00"),
        ("if 3 pens cost $4.50 how much do 7 pens cost", r"\$10.50"),
        ("if 3 pens cost 4.50 birr how much do 7 pens cost", r"10.50\ \text{birr}"),
        ("if 4 kg of sugar cost 260 ETB, how much do 10 kg cost?", r"650.00\ \text{ETB}"),
        ("if 3 books cost €36, how much do 5 books cost?", "€60.00"),
        ("a jacket costs $60 and is 25% off, whats the sale price", r"\$45.00"),
        ("simple interest on $1200 at 5% per year for 4 years", r"\$240.00"),
    ],
)
async def test_a_formula_result_in_money_is_shown_as_money(text: str, answer: str) -> None:
    verified = await _verified(text)
    assert verified is not None
    assert verified.display_answer == answer
    assert f"Verified result: {answer}" in verified.text


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # A count a sum of money buys: the proportion's terms paired cost with cost.
        ("3 pencils cost $1.20. How many pencils can I buy for $4?", "10"),
        ("5 apples cost €2.50. How many apples can I buy for €10?", "20"),
        # No money written: the result is a plain number, as before.
        ("if 3 kg of rice cost 12 how much do 7 kg cost", "28"),
        ("a jacket costs 60 and is 25% off, whats the sale price", "45"),
    ],
)
async def test_a_result_that_is_no_sum_of_money_keeps_no_currency(text: str, answer: str) -> None:
    verified = await _verified(text)
    assert verified is not None
    assert verified.canonical_answer == answer
    assert verified.display_answer is None


async def test_a_worked_card_the_server_writes_shows_the_money_too() -> None:
    verified = await _verified("a jacket costs $60 and is 25% off, whats the sale price")
    assert verified is not None and verified.worked_reply is not None
    assert "```answer\n\\$45.00\n```" in verified.worked_reply
