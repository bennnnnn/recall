"""A sum of money on an answer card is written to the cent (2026-11-30): "€36" beside "$10.95"
was one card rule for money and another for everything else."""

from __future__ import annotations

import pytest

from app.modules.chat.card_money import money_to_cent
from app.modules.chat.card_numbers import card_numbers
from app.services.rounding_rule import RULE


@pytest.mark.parametrize(
    ("body", "shown"),
    [
        ("verified: true\n\\$4\n", "verified: true\n\\$4.00\n"),
        ("C = \\mathrm{€}36", "C = \\mathrm{€}36.00"),
        ("€36", "€36.00"),
        ("36 €", "36.00 €"),
        ("\\text{\\$}4", "\\text{\\$}4.00"),
        ("T = 3.5\\,\\mathrm{dollars}", "T = 3.50\\,\\mathrm{dollars}"),
        ("36\\ \\text{ETB}", "36.00\\ \\text{ETB}"),
        ("12.5\\ \\text{birr}", "12.50\\ \\text{birr}"),
    ],
)
def test_a_sum_of_money_is_written_to_the_cent(body: str, shown: str) -> None:
    assert money_to_cent(body) == shown


@pytest.mark.parametrize(
    "body",
    [
        "\\$10.95",
        # A price to a fraction of a cent keeps its digits.
        "\\$3.459",
        # A scale word, a digit group, a decimal comma: left as written.
        "\\$1.5 million",
        "\\$1{,}200",
        "\\$12{,}5",
        # No money: a count, a measure, a weight in pounds.
        "x = 4",
        "4 pencils",
        "10\\ \\text{pounds}",
        "2.5\\,\\mathrm{m/s}",
    ],
)
def test_anything_else_is_left_as_written(body: str) -> None:
    assert money_to_cent(body) == body


def test_the_card_rule_writes_money_cards_to_the_cent() -> None:
    text = "**Answer**\n\n```answer\nverified: false\nC = \\mathrm{€}36\n```\n"
    assert card_numbers(text, RULE) == text.replace("€}36", "€}36.00")
