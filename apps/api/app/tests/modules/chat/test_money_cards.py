"""A sum of money on a card is written to the cent (maths QA round, 2026-12-02): a car's
value came back as 10440.125 USD and a price after tax as 32.4 USD."""

from __future__ import annotations

import pytest

from app.modules.chat.card_numbers import card_numbers
from app.modules.chat.money_cards import money_to_the_cent
from app.services.rounding_rule import RULE


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            "verified: false\nV = 10440.125\\,\\mathrm{USD}\n",
            "verified: false\nV = 10440.13\\,\\mathrm{USD}\n",
        ),
        (
            "verified: false\n\\text{final}_{\\text{price}} = 32.4\\,\\mathrm{USD}",
            "verified: false\n\\text{final}_{\\text{price}} = 32.40\\,\\mathrm{USD}",
        ),
        (
            "verified: false\nP = -12.5\\,\\mathrm{USD}",
            "verified: false\nP = -12.50\\,\\mathrm{USD}",
        ),
        ("verified: false\nA = 414.5\\ \\text{birr}", "verified: false\nA = 414.50\\ \\text{birr}"),
        # The sign before the amount (live: "$\\text{final}_{price} = \\$32.4$").
        (
            "verified: false\n$\\text{final}_{\\text{price}} = \\$32.4$",
            "verified: false\n$\\text{final}_{\\text{price}} = \\$32.40$",
        ),
        ("verified: false\n€7.125", "verified: false\n€7.13"),
        # One bare dollar sign is the currency (the walkthrough's shirt: "T = $43.2").
        ("verified: false\nT = $43.2", "verified: false\nT = $43.20"),
    ],
)
def test_money_is_written_to_the_cent(body: str, expected: str) -> None:
    assert money_to_the_cent(body) == expected


@pytest.mark.parametrize(
    "body",
    [
        "verified: false\nA = 12597.12\\,\\mathrm{birr}",  # already to the cent
        "verified: false\n2700\\,\\mathrm{birr}",  # a whole amount stays whole
        "verified: false\n0.004\\,\\mathrm{USD}",  # below ten cents keeps its figures
        "verified: false\nv = 12.5\\,\\mathrm{m/s}",  # not money
        "verified: false\nx = 12.5",
        "verified: false\n\\$4.00",
        "verified: false\n\\$0.004",
        "verified: false\n\\$12",
        "verified: false\n$43.2$",  # maths delimiters around a plain number
        "verified: false\n$x = 43.2$",
        "verified: false\n0.125\\,\\mathrm{USD/pen}",  # a unit price
        "verified: false\nc = 3.459\\ \\text{USD per gallon}",
        "verified: true\nV = 10440.125\\,\\mathrm{USD}",  # a checked card is its solver's
    ],
)
def test_other_cards_stay(body: str) -> None:
    assert money_to_the_cent(body) == body


def test_card_rule_writes_the_money_card_to_the_cent() -> None:
    reply = "**Answer**\n\n```answer\nverified: false\nV = 10440.125\\,\\mathrm{USD}\n```\n"
    assert "V = 10440.13\\,\\mathrm{USD}" in card_numbers(reply, RULE)
