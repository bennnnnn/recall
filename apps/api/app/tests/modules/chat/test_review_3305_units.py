"""Review of #3305: a nearest unit is each value's own, in any way the card writes the unit."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.card_numbers import card_numbers
from app.services.stem.rounding_rule import asked_precision
from app.services.stem.school_rounding import asked_rounding


@pytest.mark.parametrize(
    ("question", "card", "shown"),
    [
        (
            "Find the time of flight, and the range to the nearest metre.",
            "t = 2.45\\,\\mathrm{s},\\quad R = 24.3\\,\\mathrm{m}",
            "t = 2.45\\,\\mathrm{s},\\quad R = 24\\,\\mathrm{m}",
        ),
        (
            "Find the time of flight, and the range to the nearest metre.",
            "t = 1.53\\,\\mathrm{s}, R = 19.86\\,\\mathrm{m}",
            "t = 1.53\\,\\mathrm{s}, R = 20\\,\\mathrm{m}",
        ),
        (
            "Find the time of flight, and the range to the nearest metre.",
            "t = 0.45\\,\\mathrm{s},\\;R = 13.55\\,\\mathrm{m}",
            "t = 0.45\\,\\mathrm{s},\\;R = 14\\,\\mathrm{m}",
        ),
        (
            "Find the time of flight, and the range to the nearest metre.",
            "t = 0.45\\,\\mathrm{s},\\ R = 13.55\\,\\mathrm{m}",
            "t = 0.45\\,\\mathrm{s},\\ R = 14\\,\\mathrm{m}",
        ),
        (
            "Find the time of flight, and the range to the nearest metre.",
            "t = 0.45\\,\\mathrm{s},~R = 13.55\\,\\mathrm{m}",
            "t = 0.45\\,\\mathrm{s},~R = 14\\,\\mathrm{m}",
        ),
        (
            "Find the total resistance to the nearest ohm.",
            "R = 12.57\\,\\Omega",
            "R = 13\\,\\Omega",
        ),
        (
            "Keep 4 significant figures during the calculation and give the final answer to "
            "the nearest metre.",
            "R = 18.52\\,\\mathrm{m}",
            "R = 19\\,\\mathrm{m}",
        ),
        (
            "Use g = 9.81 m/s² (3 s.f.). Give the height to the nearest metre.",
            "h = 18.52\\,\\mathrm{m}",
            "h = 19\\,\\mathrm{m}",
        ),
        (
            "A ruler reads to 2 decimal places. Give the length to the nearest metre.",
            "L = 18.52\\,\\mathrm{m}",
            "L = 19\\,\\mathrm{m}",
        ),
        (
            "Find the length to the nearest metre.",
            "L = 1.852 \\times 10^{1}\\,\\mathrm{m}",
            "L = 19\\,\\mathrm{m}",
        ),
    ],
)
def test_a_nearest_unit_rounds_the_values_in_it(question: str, card: str, shown: str) -> None:
    reply = f"**Answer**\n\n```answer\nverified: false\n{card}\n```"
    assert shown in card_numbers(reply, asked_precision(question))


def test_figures_asked_of_the_answer_still_win_over_a_nearest_unit() -> None:
    text = "How far is it to the nearest metre mark? Give your answer to 3 significant figures."
    assert asked_rounding(text)[:2] == (3, -1)


@pytest.mark.parametrize("unit", ["cm²", "cm^2", "m/s", "metre per second", "cm squared"])
def test_the_first_word_of_a_longer_unit_is_no_unit_asked(unit: str) -> None:
    question = f"Find its circumference and the other value to the nearest {unit}."
    assert asked_rounding(question) == (0, -1, None)
