""" "Graph it" after a solved system draws both of its lines (stem-math-a#21, #22, 2026-12-03).

"Solve the system 2x + 3y = 12 and x \u2212 y = 1", then "can you graph it?", drew the flat line
y = 1: the typographic minus in "x \u2212 y = 1" hid that "y = 1" was one side of an equation, and
that reading came before the system's own lines.
"""

from __future__ import annotations

import pytest

from app.modules.math.tools.graph_followup import resolve_graph_followup


@pytest.mark.parametrize(
    "prior",
    [
        "Solve the system 2x + 3y = 12 and x \u2212 y = 1",
        "Solve the system 2x + 3y = 12 and x - y = 1",
        # Swapped: the leading "x" was taken for filler before a typed minus (review).
        "Solve the system x \u2212 y = 1 and 2x + 3y = 12",
    ],
)
def test_graph_it_after_a_system_draws_both_lines(prior: str) -> None:
    content, skip = resolve_graph_followup("can you graph it?", [prior])
    assert not skip
    assert content.startswith("graph ")
    lines = content.removeprefix("graph ").split(" and ")
    assert len(lines) == 2
    assert all("x" in line for line in lines)  # never the flat y = 1 or y = -1


def test_named_lines_are_still_drawn() -> None:
    content, _ = resolve_graph_followup(
        "graph it", ["what is the slope of y = 3x + 2 and y = 2x + 3"]
    )
    assert content == "graph 3x + 2 and 2x + 3"


def test_an_em_dash_before_a_named_line_is_prose() -> None:
    content, skip = resolve_graph_followup(
        "graph it", ["what is the slope of this line \u2014 y = 3x + 2"]
    )
    assert not skip and content == "graph 3x + 2"


def test_a_systems_lines_come_before_the_named_ones() -> None:
    content, _ = resolve_graph_followup("graph it", ["find where y = x^2 and y = 2x + 3 meet"])
    lines = content.removeprefix("graph ").split(" and ")
    assert len(lines) == 2


def test_a_system_read_with_a_word_in_a_side_falls_back_to_the_named_lines() -> None:
    """ "do y" read as a side gave (2x + 1)/(d·o), which drew nothing (review of #2802)."""
    content, skip = resolve_graph_followup(
        "graph it", ["where do y = 2x + 1 and y = -x + 4 intersect"]
    )
    assert not skip
    # The second line runs into "intersect" and is no curve, as on main: one line, never
    # the (2x + 1)/(d·o) the system reader made.
    assert content == "graph 2x + 1"


@pytest.mark.parametrize(
    ("prior", "drawn"),
    [
        ("integrate y = x squared plus one", "graph x^2 + 1"),
        ("what is the derivative of f(x) = x squared", "graph x^2"),
    ],
)
def test_maths_words_stay_in_the_named_line(prior: str, drawn: str) -> None:
    """Spoken maths is the line itself, never cut as prose (review of #2802)."""
    content, _ = resolve_graph_followup("graph it", [prior])
    assert content == drawn


@pytest.mark.parametrize(
    "prior",
    [
        "my teacher gave us this one \u2013 y = 2x + 5",
        "Here's the function \u2013 f(x) = x^2 - 4",
    ],
)
def test_a_dash_after_a_word_is_prose(prior: str) -> None:
    """An en dash after a word introduces the line; it is no minus (review of #2802)."""
    content, skip = resolve_graph_followup("graph it", [prior])
    assert not skip and content.startswith("graph ")


def test_a_typed_minus_before_y_is_a_term_where_the_named_lines_answer() -> None:
    """The circle is no curve of x, so the named lines answer: "x \u2212 y = 1" is never
    y = 1 (review of #2802)."""
    content, _ = resolve_graph_followup(
        "graph it", ["Solve the system x^2 + y^2 = 25 and x \u2212 y = 1"]
    )
    assert content != "graph 1"
