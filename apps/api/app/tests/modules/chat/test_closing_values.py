"""A closing line's point says the card's values (``closing_values``)."""

from __future__ import annotations

from app.modules.chat.closing_values import held_closing_values

_CARD = (
    "```answer\nverified: false\nx_m = 1\\,\\mathrm{units},\\quad y_m = -1\\,\\mathrm{units}\n```"
)
_QUESTION = "Find the distance between A(−2, 3) and B(4, −5), and the midpoint of AB."


def test_closing_point_with_one_wrong_number_takes_the_cards() -> None:
    # Maths round c01 (2026-12-02): the closing line said B's y for the midpoint's.
    text = f"**Answer (b)**\n\n{_CARD}\n\nThe midpoint of the segment AB is **(1, −5)**."
    out = held_closing_values(text, _QUESTION)
    assert out.endswith("The midpoint of the segment AB is **(1, −1)**.")


def test_closing_point_the_question_gives_stays() -> None:
    text = f"{_CARD}\n\nIt is halfway between A(−2, 3) and **B(4, −5)**, at (1, −1)."
    assert held_closing_values(text, _QUESTION) == text


def test_closing_point_said_alongside_the_cards_own_stays() -> None:
    text = f"{_CARD}\n\nThe midpoint is **(1, −1)**; the point **(1, 7)** lies above it."
    assert held_closing_values(text, "Find the midpoint of (−2, 3) and (4, −5).") == text


def test_closing_point_that_differs_in_two_places_stays() -> None:
    text = f"{_CARD}\n\nCompare it with **(4, 6)**."
    assert held_closing_values(text, _QUESTION) == text


def test_rounded_restatement_is_the_same_value() -> None:
    card = "```answer\nverified: false\n(1.25, -0.33)\n```"
    text = f"{card}\n\nThe point is **(1.250, −0.333)**."
    assert held_closing_values(text, "") == text


def test_card_with_words_is_not_read() -> None:
    card = "```answer\nverified: false\nx = 1 \\text{ or } x = 2\n```"
    text = f"{card}\n\nSo the roots are **(1, 3)**."
    assert held_closing_values(text, "") == text


def test_points_after_a_roots_card_and_plain_brackets_stay() -> None:
    # Review of #2717: a roots card is no point, and a plain bracket is no restated answer.
    roots = "```answer\nverified: true\nx = 2,\\quad x = -3\n```"
    text = f"{roots}\n\nSo the graph crosses the x-axis at **(2, 0)** and **(−3, 0)**."
    assert held_closing_values(text, "") == text
    plain = f"{_CARD}\n\n**Try one:** find the midpoint of (1, 3) and (5, 7)."
    assert held_closing_values(plain, _QUESTION) == plain


def test_a_card_that_is_one_bracket_is_restated_to_its_values() -> None:
    card = "```answer\nverified: false\nM = (1, -1)\n```"
    text = f"{card}\n\nThe midpoint is **(1, −5)**."
    assert held_closing_values(text, _QUESTION).endswith("The midpoint is **(1, −1)**.")
