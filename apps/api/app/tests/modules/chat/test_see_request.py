"""A request to see something (``turn_reading.see_request``): only its words are read."""

from __future__ import annotations

import pytest

from app.modules.turn_reading.see_request import (
    asks_for_a_drawing,
    asks_to_see,
    see_request_object,
)


@pytest.mark.parametrize(
    ("line", "named"),
    [
        ("Draw it", "it"),
        ("please graph this", "this"),
        ("can you plot that please?", "that"),
        ("Plot", ""),
        ("graph the curve", "the curve"),
        ("draw me a cat", "me a cat"),
        ("show me", None),
        ("what is a graph", None),
    ],
)
def test_a_request_to_see_names_what_it_draws(line: str, named: str | None) -> None:
    assert see_request_object(line) == named


@pytest.mark.parametrize(
    ("line", "asks"),
    [
        ("Draw it", True),
        ("Plot", True),
        ("show it", True),
        ("show me that", True),
        ("can I see it?", True),
        ("a picture of it", True),
        ("Show me a photo of it please", True),
        ("draw a picture of it", True),
        # A subject of its own, the working, or an offer accepted: no request to see "it".
        ("show me", False),
        ("show me how", False),
        ("show me the steps", False),
        ("show me a picture of the Eiffel Tower", False),
        ("show it at night", False),
        ("show that sin(x)^2 + cos(x)^2 = 1", False),
        ("a picture of a cat", False),
        ("show me her image", False),
        ("give me that", False),
        ("send me that", False),
        # Another script: the words read here are English.
        ("画出来", False),
        ("нарисуй это", False),
    ],
)
def test_a_request_to_see_it_names_nothing_of_its_own(line: str, asks: bool) -> None:
    assert asks_to_see(line) is asks


@pytest.mark.parametrize(
    "line, drawing",
    [
        ("Draw it", True),
        ("graph this please", True),
        ("can you sketch that", True),
        ("a picture of it", True),
        ("Show me that", False),
        ("show it", False),
        ("can I see it?", False),
    ],
)
def test_a_drawing_is_asked_for_in_drawing_words(line: str, drawing: bool) -> None:
    """ "Show me that" after a solve asks for the working; only drawing words ask for the
    figure alone (review, 2026-11-10)."""
    assert asks_for_a_drawing(line) is drawing


@pytest.mark.parametrize(
    ("line", "still"),
    [
        ("draw it", True),
        ("graph it", True),
        ("animate it", False),
        ("please simulate it", False),
        # The moving picture named, not only the verb (review of #3117, round 2).
        ("show me an animation of it", False),
        ("a simulation of it", False),
    ],
)
def test_a_still_picture_answers_no_request_to_see_it_move(line: str, still: bool) -> None:
    """Review of #3117: "animate it" after "graph y = sin(x)" got the same still graph."""
    from app.modules.turn_reading.see_request import asks_to_see, asks_to_see_still

    assert asks_to_see(line)
    assert asks_to_see_still(line) is still


@pytest.mark.parametrize(
    "line", ["animate it", "simulate it", "show me an animation of it", "can you animate this"]
)
def test_a_request_to_see_it_move_is_no_graph_follow_up(line: str) -> None:
    """Review of #3117, round 2: "animate it" after "graph y = sin(x)" read as a graph
    follow-up ("graph sin(x)"), and the still graph came back as an instant reply."""
    from app.modules.math.tools.graph_followup import is_graph_followup, resolve_graph_followup

    assert not is_graph_followup(line)
    content, _ = resolve_graph_followup(line, ["graph y = sin(x)"])
    assert not content.startswith("graph ")
