"""A follow-up that adds a curve to the chat's graph keeps the graph's curves.

"Now add y = x - 1 on the same graph and find where they meet" after "Graph y = x^2 - 4x + 3"
drew the line alone, on a window from -0.5 to 1.5 that showed (1, 0) but not (4, 3)
(pre-launch test, 2026-12-01). The earlier message's curves are the question's too, a curve
the reply's description left out is drawn, and the window holds both meeting points.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.math.drawing.build import drawn_fences
from app.modules.math.drawing.plot_question import adds_onto_a_graph

_PARABOLA = "Graph y = x^2 - 4x + 3"
_LINE_ONLY = '{"kind":"plot","items":[{"item":"curve","name":"g","y":"x - 1"}]}'
_BOTH = (
    '{"kind":"plot","items":[{"item":"curve","name":"f","y":"x^2 - 4x + 3"},'
    '{"item":"curve","name":"g","y":"x - 1"},{"item":"points","of":"f","show":["crossings"]}]}'
)


def _plot(description: str, texts: list[str]) -> dict[str, Any]:
    fences = drawn_fences([description], texts, "", None)
    assert len(fences) == 1, fences
    return json.loads(fences[0].split("```graph\n", 1)[1].split("\n```", 1)[0])


def _labels(plot: dict[str, Any]) -> list[str]:
    return [curve["label"] for curve in plot["curves"]]


@pytest.mark.parametrize("description", [_LINE_ONLY, _BOTH])
@pytest.mark.parametrize(
    "line",
    [
        "now add y = x - 1 on the same graph and find where they meet",
        "Plot y = x - 1 on the same axes",
        "also graph y = x - 1",
    ],
)
def test_the_earlier_curve_stays_on_the_graph(description: str, line: str) -> None:
    plot = _plot(description, [line, _PARABOLA])
    assert _labels(plot) == ["y = x² − 4x + 3", "y = x − 1"]
    # Both meeting points, (1, 0) and (4, 3), are in the window.
    assert plot["x_min"] <= 1 and plot["x_max"] >= 4
    assert plot["y_min"] <= 0 and plot["y_max"] >= 3


def test_a_curve_the_reply_draws_from_an_earlier_message_keeps_its_graph() -> None:
    plot = _plot(_BOTH, ["find where y = x - 1 meets it", _PARABOLA])
    assert _labels(plot) == ["y = x² − 4x + 3", "y = x − 1"]


def test_a_new_graph_replaces_the_old_one() -> None:
    plot = _plot(_LINE_ONLY, ["Now graph y = x - 1 instead", _PARABOLA])
    assert _labels(plot) == ["y = x − 1"]


@pytest.mark.parametrize(
    ("line", "adds"),
    [
        ("now add y = x - 1 on the same graph", True),
        ("put y = 2x on that graph", True),
        ("graph y = x^3 too", True),
        ("Now graph y = x - 1 instead", False),
        ("Graph y = x^2 + 1", False),
        ("what is the graph of y = x - 1?", False),
    ],
)
def test_a_message_adds_onto_a_graph_by_its_words(line: str, adds: bool) -> None:
    assert adds_onto_a_graph(line) is adds
