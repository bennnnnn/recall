"""An answer's restatement stays a line, and a lone part (a) heading is the Answer.

Under "**Answer**", "$x = 3$" and "$y = 1$" then "**x = 3** and **y = 1**" became one card,
"$x = 3$, $y = 1$, x = 3 and y = 1"; under part (b)'s "$y = 1$", "x = 3 and y = 1" became
"$y = 1$, x = 3 and y = 1". A reply that wrote "**Answer**" then "**Answer (a)** 2.02 s" to a
question in no parts saved both headings and no card (2026-12-14).
"""

from __future__ import annotations

import re

from app.services.part.answer_cards import land_part_answer_cards, one_answer_heading
from app.services.stem.answer_fence import land_answer_card


def _cards(text: str) -> list[str]:
    return [body.split("\n")[-1] for body in re.findall(r"```answer\n(.*?)\n```", text, re.S)]


def test_a_line_restating_the_values_stays_under_the_card() -> None:
    text = "**Answer**\n\n$x = 3$  \n$y = 1$\n\n\n**x = 3** and **y = 1**\n"

    landed = land_answer_card(text, None)

    assert _cards(landed) == ["x = 3,\\quad y = 1"]
    assert landed.rstrip().endswith("**x = 3** and **y = 1**")


def test_a_summary_after_a_part_answer_is_no_value_of_it() -> None:
    text = (
        "**(a) x**\n\n$3x = 9$\n\n**Answer (a)**\n\n$x = 3$\n\n"
        "**(b) y**\n\n$y = 7 - 6$\n\n**Answer (b)**\n\n$y = 1$\nx = 3 and y = 1\n"
    )

    landed = land_part_answer_cards(text) or ""

    assert _cards(landed) == ["x = 3", "y = 1"]


def test_a_line_adding_a_root_is_the_answer() -> None:
    """ "$x = 2$ or $x = -2$" under "$x = 2$" says more: it is the card, both roots on it."""
    text = "**Answer**\n\n$x = 2$\n\n$x = 2$ or $x = -2$\n"
    assert _cards(land_answer_card(text, None)) == ["$x = 2$ or $x = -2$"]


def test_both_roots_stay_one_card() -> None:
    assert _cards(land_answer_card("**Answer**\n\n$x = 2$\n$x = -2$\n", None)) == [
        "x = 2,\\quad x = -2"
    ]


def test_a_lone_part_a_heading_is_the_answer() -> None:
    text = "**Answer**\n\n**Answer (a)** $2.02\\,\\mathrm{s}$\n\nIt starts from rest."

    one = one_answer_heading(text)

    assert one.count("**Answer") == 1
    assert _cards(land_answer_card(one, None)) == ["2.02\\,\\mathrm{s}"]


def test_answers_in_parts_keep_their_letters() -> None:
    text = "**Answer (a)**\n\n$1$\n\n**Answer (b)**\n\n$2$"
    assert one_answer_heading(text) == text
