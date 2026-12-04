"""A curve the same either side of its one turn is drawn with the turn in the middle
(stem-math-a#34, #65, 2026-12-03).

"graph y = x² - 4x + 3 and show the vertex": its places (y-intercept, roots, vertex) lie in
[0, 3], and the window [-0.36, 3.36] showed the left arm up to 4.6 and the right only to 0.9.
"""

from __future__ import annotations

import json

import pytest

from app.modules.math.drawing.build import drawn_fence
from app.modules.math.schemas.plot import PlotGraphSpec


def _window(question: str, *ys: str) -> tuple[float, float]:
    items = [{"item": "curve", "name": "y", "y": y} for y in ys]
    fence = drawn_fence(json.dumps({"kind": "plot", "items": items}), [question], "")
    assert fence is not None
    graph = PlotGraphSpec.model_validate_json(fence.split("\n", 1)[1].rsplit("\n```", 1)[0])
    return graph.x_min, graph.x_max


@pytest.mark.parametrize(
    ("question", "y", "turn"),
    [
        ("graph y = x² − 4x + 3 and show the vertex", "x^2 - 4x + 3", 2.0),
        ("Draw the graph of f(x) = |x − 2| − 1", "|x - 2| - 1", 2.0),
        ("Graph y = -(x+1)^2 + 4", "-(x+1)^2 + 4", -1.0),
    ],
)
def test_a_symmetric_curve_is_drawn_about_its_turn(question: str, y: str, turn: float) -> None:
    x_min, x_max = _window(question, y)
    assert x_min - turn == pytest.approx(turn - x_max, abs=1e-6)
    assert x_min < 0 < x_max  # the y-axis still shows


@pytest.mark.parametrize(
    ("question", "ys", "window"),
    [
        # One-sided about its turn: its places still set the window.
        ("Graph y = x e^x", ("x e^x",), (-1.5, 0.5)),
        # A stated interval is shown as it is.
        ("Graph y = x^2 - 4x + 3 for 0 <= x <= 5", ("x^2 - 4x + 3",), (-0.6, 5.6)),
        # Two turns: no one middle.
        ("Graph y = x^3 - 3x", ("x^3 - 3x",), (-2.15, 2.15)),
    ],
)
def test_other_windows_are_unchanged(
    question: str, ys: tuple[str, ...], window: tuple[float, float]
) -> None:
    assert _window(question, *ys) == pytest.approx(window, abs=0.01)
