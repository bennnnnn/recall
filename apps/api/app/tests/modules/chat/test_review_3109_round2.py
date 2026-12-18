"""Review of #3109, round 2: a unit's nearest reaches no other card on any path, a question's
value below one carries its significant digits, and a count of one asks a precision."""

from __future__ import annotations

import pytest

from app.modules.chat.precision_reply import rounded_again
from app.modules.chat.worked.card_zeros import working_zeros
from app.modules.chat.worked.chain_cards import held_to_chains
from app.modules.chat.worked.worked_figures import card_answer
from app.modules.chat.worked.worked_solution import Answer
from app.services.stem.rounding_rule import asked_precision, rounding_asked
from app.services.stem.school_rounding import asked_rounding

_LADDER = (
    "$\\theta = \\arctan(2.5) = 66.4218^\\circ$\n\n**Answer (a)**\n\n"
    "```answer\nverified: true\n\\theta = 66.42^\\circ\n```\n\n"
    "$h = \\sqrt{25 - 4} = 4.58258\\,\\mathrm{m}$\n\n**Answer (b)**\n\n"
    "```answer\nverified: true\nh = 4.58\\,\\mathrm{m}\n```"
)


def test_a_nearest_degree_said_alone_rounds_only_the_angle_again() -> None:
    """ "Round it to the nearest degree" after θ and h: h = 4.58 m, never 5 m."""
    again = rounded_again("round it to the nearest degree", _LADDER)
    assert again is not None
    assert "\\theta = 66^\\circ" in again and "h = 4.58\\,\\mathrm{m}" in again


def test_the_worked_layout_s_card_takes_a_nearest_degree_only_in_degrees() -> None:
    """worked_layout's card: h = 4.625 m was carded 5 m beside the angle asked."""
    question = (
        "A 5 m ladder leans on a wall with its foot 1.9 m out. Find the angle with the ground "
        "to the nearest degree, and the height it reaches."
    )
    asked = rounding_asked(question)
    assert card_answer(Answer(symbol="h", value="4.625", unit="m"), asked).value == "4.63"
    assert card_answer(Answer(symbol="\\theta", value="67.67", unit="°"), asked).value == "68"


def test_a_card_held_to_its_chain_keeps_the_rule_beside_a_nearest_degree() -> None:
    """chain_cards: a force worked to 99.02 N under a card of 99.4 N was corrected to 99 N."""
    question = "Find the angle to the nearest degree and the force on the wall."
    reply = (
        "$F = 40.5 \\times 2.445 = 99.02\\,\\mathrm{N}$\n\n**Answer**\n\n"
        "```answer\nverified: false\nF = 99.4\\,\\mathrm{N}\n```"
    )
    text, _notes = held_to_chains(reply, question, asked_precision(question))
    assert "F = 99.02\\,\\mathrm{N}" in text


def test_a_value_below_one_carries_its_significant_digits() -> None:
    """A pH from 0.0010 M is 3.00 (two figures): its working's 3.000 adds no place."""
    reply = (
        "$pH = -\\log(0.0010) = 3.000$\n\n**Answer**\n\n```answer\nverified: false\npH = 3.00\n```"
    )
    question = "Find the pH of a 0.0010 M HCl solution."
    assert working_zeros(reply, question, lambda body: None) == reply


@pytest.mark.parametrize(
    ("text", "asked"),
    [
        ("Da el resultado con una cifra significativa.", (1, -1)),
        ("Calcula con 1 decimal.", (0, 1)),
        ("Redondea a un decimal.", (0, 1)),
        ("Arrondis à une décimale.", (0, 1)),
        ("Donne le résultat avec un chiffre significatif.", (1, -1)),
        ("Calcule com uma casa decimal.", (0, 1)),
        # A decimal number asked is no place.
        ("Convierte 3/4 a un decimal.", (0, -1)),
    ],
)
def test_a_count_of_one_asks_a_precision(text: str, asked: tuple[int, int]) -> None:
    assert asked_rounding(text)[:2] == asked
