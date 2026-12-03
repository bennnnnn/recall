"""A sum of money on a card is written to the cent, its thousands grouped (maths QA round,
2026-12-02): a car's value came back as 10440.125 USD and a price after tax as 32.4 USD. The
owner's rule (2026-12-02): every amount to the cent, a 5 rounding up, ``{,}`` between its
thousands in TeX."""

from __future__ import annotations

import pytest

from app.modules.chat.money_cards import money_to_the_cent
from app.modules.chat.worked.card_numbers import card_numbers
from app.services.stem.rounding_rule import RULE


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            "verified: false\nV = 10440.125\\,\\mathrm{USD}\n",
            "verified: false\nV = 10{,}440.13\\,\\mathrm{USD}\n",
        ),
        # Already to the cent, its thousands grouped.
        (
            "verified: false\nA = 12597.12\\,\\mathrm{birr}",
            "verified: false\nA = 12{,}597.12\\,\\mathrm{birr}",
        ),
        # A whole amount is written to the cent too.
        ("verified: false\n2700\\,\\mathrm{birr}", "verified: false\n2{,}700.00\\,\\mathrm{birr}"),
        ("verified: false\n\\$12", "verified: false\n\\$12.00"),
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
        "verified: false\n0.004\\,\\mathrm{USD}",  # below ten cents keeps its figures
        "verified: false\nv = 12.5\\,\\mathrm{m/s}",  # not money
        "verified: false\nx = 12.5",
        "verified: false\n\\$4.00",
        "verified: false\n\\$0.004",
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
    assert "V = 10{,}440.13\\,\\mathrm{USD}" in card_numbers(reply, RULE)


def test_a_bare_dollar_is_put_back_and_the_card_own_escape_kept() -> None:
    """Review (#2693): only the signs read as bare go back bare."""
    body = "verified: false\nT = $43.2\\text{ (tax } \\$3.2\\text{)}"
    assert money_to_the_cent(body) == "verified: false\nT = $43.20\\text{ (tax } \\$3.20\\text{)}"
    kept = "verified: false\nT = $43.20 \\text{ vs } \\$40"
    assert money_to_the_cent(kept) == "verified: false\nT = $43.20 \\text{ vs } \\$40.00"


def test_an_ellipsis_goes_with_the_rounding() -> None:
    assert (
        money_to_the_cent("verified: false\nV = \\$12.3456\\ldots")
        == "verified: false\nV = \\$12.35"
    )


def test_a_precision_asked_or_a_server_value_keeps_the_card() -> None:
    """Review (#2693): "to 3 decimal places" wins; a formal reader's \\$0.125 is its own."""
    from app.services.stem.rounding_rule import asked_precision

    reply = "**Answer**\n\n```answer\nverified: false\nV = \\$10440.125\n```\n"
    assert "10440.125" in card_numbers(reply, asked_precision("to 3 decimal places"))


@pytest.mark.parametrize(
    "body",
    [
        "verified: false\n€ 1.234,56",  # a decimal comma
        "verified: false\n\\$1.234 \\text{ million}",  # a scale word
        "verified: false\n\\$2.345k",
    ],
)
def test_a_decimal_comma_or_a_scale_word_keeps_the_amount(body: str) -> None:
    """Review (#2702): their digits are no cents."""
    assert money_to_the_cent(body) == body


def test_the_writer_card_reads_back() -> None:
    """Review (#2702): a card in the writer's TeX form is read as its number."""
    from app.services.stem.answer_check import read_verified_value

    read = read_verified_value("verified: false\nV = 10{,}440.13")
    assert read is not None and float(read.numbers[0].value) == 10440.13


@pytest.mark.parametrize("body", ["verified: false\n€3,50", "verified: false\nR\\$ 3,50"])
def test_a_whole_amount_before_a_decimal_comma_is_kept(body: str) -> None:
    assert money_to_the_cent(body) == body


@pytest.mark.parametrize(
    ("body", "card"),
    [
        ("verified: false\nn = 45\\,\\text{cents}", "n = 45\\,\\text{cents}"),  # a minor unit
        ("verified: false\n¥1500", "¥1{,}500"),  # no cents in yen
        ("verified: false\n1500.4\\,\\mathrm{JPY}", "1{,}500\\,\\mathrm{JPY}"),
        ("verified: false\n\\$3M", "\\$3M"),  # a scale word, any case
        ("verified: false\n\\$2\\,\\text{million}", "\\$2\\,\\text{million}"),
        ("verified: false\n€0.0333\\ldots", "€0.0333\\ldots"),  # its "…" kept
    ],
)
def test_review_2702_round_2(body: str, card: str) -> None:
    assert money_to_the_cent(body).split("\n")[1] == card


@pytest.mark.parametrize(
    ("body", "card"),
    [
        ("verified: false\n\\$3\\,\\mathrm{million}", "\\$3\\,\\mathrm{million}"),
        ("verified: false\n\\$7 \\text{ trillion}", "\\$7 \\text{ trillion}"),
        ("verified: false\n\\$2~millones", "\\$2~millones"),
        ("verified: false\n¥7.50", "¥7.50"),  # the yuan's sign too: its cents kept
        ("verified: false\nV = 4 × 10^{-3}\\,\\mathrm{USD}", "V = 4 × 10^{-3}\\,\\mathrm{USD}"),
        ("verified: false\nC(x) = \\$2x + \\$15", "C(x) = \\$2x + \\$15"),  # a formula
        ("verified: false\nV = 1500\\,\\text{yen}", "V = 1{,}500\\,\\text{yen}"),
    ],
)
def test_review_2702_round_3(body: str, card: str) -> None:
    assert money_to_the_cent(body).split("\n")[1] == card
