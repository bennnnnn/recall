"""A sum of money in a model's setup is in the currency the question writes beside it."""

from __future__ import annotations

import json

import pytest

from app.services.formal.answer import card_maths_of
from app.services.formal.money import currency_key, currency_mark, money_latex
from app.services.formal.problem import FormalProblem
from app.services.formal.solve import solve_formal

_COST = "3 pencils cost $1.20, how much do 10 cost?"


def _setup(price_unit: str = "currency:$", asked_unit: str = "currency:$", quote: str = "$1.20"):
    return FormalProblem.model_validate(
        {
            "givens": [
                {"symbol": "n1", "value": "3", "unit": "", "quote": "3 pencils"},
                {"symbol": "c1", "value": "1.20", "unit": price_unit, "quote": quote},
                {"symbol": "n2", "value": "10", "unit": "", "quote": "10 cost"},
            ],
            "unknowns": [{"symbol": "c2", "unit": asked_unit}],
            "equations": ["c2 = c1/n1*n2"],
            "asked": [{"symbol": "c2", "unit": asked_unit, "answer": 4}],
        }
    )


def test_a_price_is_solved_in_its_currency() -> None:
    result = json.loads(solve_formal(_setup().model_dump_json(), _COST))
    assert result["solved"]
    value = result["answers"][0]
    assert (value["value"], value["unit"], value["agrees"]) == (4.0, "currency:$", True)
    assert card_maths_of(value["value"], value["unit"]) == "\\$4.00"


@pytest.mark.parametrize(
    ("price_unit", "asked_unit", "quote", "reason"),
    [
        # A currency the question never writes beside the amount.
        ("currency:€", "currency:€", "$1.20", "currency of c1 is not in its words"),
        # An answer in a currency no given is in.
        ("currency:$", "currency:€", "$1.20", "currency"),
        # A price with no currency set against one with: kinds that do not add.
        ("", "currency:$", "$1.20", "currency"),
    ],
)
def test_a_currency_is_held_to_the_question(
    price_unit: str, asked_unit: str, quote: str, reason: str
) -> None:
    result = json.loads(
        solve_formal(_setup(price_unit, asked_unit, quote).model_dump_json(), _COST)
    )
    assert not result["solved"]
    assert result["reason"] == reason


@pytest.mark.parametrize(
    ("value", "mark", "shown"),
    [
        (4.0, "$", "\\$4.00"),
        (36.0, "€", "€36.00"),
        (650.0, "ETB", "650.00\\ \\text{ETB}"),
        (12.5, "ብር", "12.50\\ \\text{ብር}"),
        # Below a cent, or past it: its real value, never a cent it is not.
        (0.004, "$", "\\$0.004"),
        (2 / 500, "$", "\\$0.004"),
        (250 / 7, "$", "\\approx \\$35.71"),
        (0.5142857142857, "₹", "\\approx ₹0.51"),
        # A mark with a TeX special in it is written out.
        (4.0, "R$", "4.00\\ \\text{R\\$}"),
        # Ten cents up: to the cent, grouped, ≈ where it rounds (owner, 2026-12-02).
        (10440.125, "$", "\\approx \\$10{,}440.13"),
        (279866336 * 1.15, "$", "\\$321{,}846{,}286.40"),  # exact, whatever the float
        # Yen has no cents; a ¥ amount with cents is the yuan's (review, #2702).
        (1500.0, "¥", "¥1{,}500"),
        (7.5, "¥", "¥7.50"),
        (1500.4, "JPY", "\\approx 1{,}500\\ \\text{JPY}"),
    ],
)
def test_a_sum_of_money_is_shown_to_the_cent(value: float, mark: str, shown: str) -> None:
    assert money_latex(value, mark) == shown


@pytest.mark.parametrize(
    ("unit", "mark"), [("currency:$", "$"), ("currency: ETB", "ETB"), ("USD", None), ("", None)]
)
def test_the_currency_a_unit_names(unit: str, mark: str | None) -> None:
    assert currency_mark(unit) == mark


def test_a_currency_word_in_its_two_forms_is_one_currency() -> None:
    """ "Nine pens at 1.50 dollars each, paid with a 20 dollar bill": the setup wrote
    "currency:dollars" and "currency:dollar", and was refused as two currencies, so its
    check was lost (live STEM check, 2026-12-18)."""
    question = "I bought nine pens at 1.50 dollars each and paid with a 20 dollar bill. Change?"
    setup = FormalProblem.model_validate(
        {
            "givens": [
                {"symbol": "n", "value": "9", "unit": "", "quote": "nine pens"},
                {
                    "symbol": "p",
                    "value": "1.50",
                    "unit": "currency:dollars",
                    "quote": "1.50 dollars",
                },
                {"symbol": "b", "value": "20", "unit": "currency:dollar", "quote": "20 dollar"},
            ],
            "unknowns": [{"symbol": "c", "unit": "currency:dollars"}],
            "equations": ["c = b - n*p"],
            "asked": [{"symbol": "c", "unit": "currency:dollars", "answer": 6.5}],
        }
    )
    result = json.loads(solve_formal(setup.model_dump_json(), question))
    assert result["solved"] and result["answers"][0]["value"] == 6.5


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("dollar", "dollars", True),
        ("Euro", "euros", True),
        ("рубль", "рублей", True),
        ("$", "$", True),
        ("$", "dollar", False),
        ("ETB", "birr", False),
        ("€", "£", False),
    ],
)
def test_currency_key_names_one_currency_by_its_word(one: str, other: str, same: bool) -> None:
    assert (currency_key(one) == currency_key(other)) is same
