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


def _drawn(question: str, items: list[dict[str, object]]) -> PlotGraphSpec:
    fence = drawn_fence(json.dumps({"kind": "plot", "items": items}), [question], "")
    assert fence is not None
    return PlotGraphSpec.model_validate_json(fence.split("\n", 1)[1].rsplit("\n```", 1)[0])


def test_a_centred_window_never_shows_a_root_it_does_not_mark() -> None:
    """(x - 8)^2 - 9 centred on 8 ran to 17.9, past the +-10 its roots were looked for, and
    its root at 11 crossed unmarked (review of #2807)."""
    question = "graph y = (x-8)^2 - 9 and mark the intercepts"
    graph = _drawn(question, [{"item": "curve", "name": "y", "y": "(x-8)^2 - 9"}])
    assert graph.x_max <= 10


def test_a_stated_point_beyond_the_curve_keeps_its_window() -> None:
    """A point at (8, 35) sets the window's right end; the curve is not mirrored about its
    vertex to the left of 0 for it (review of #2807)."""
    question = "graph y = x^2 - 4x + 3 and the point (8, 35)"
    items: list[dict[str, object]] = [
        {"item": "curve", "name": "y", "y": "x^2 - 4x + 3"},
        {"item": "point", "at": ["8", "35"]},
    ]
    assert _drawn(question, items).x_min > -2


def _features(y: str, working: str, *, restricted: bool = False) -> PlotGraphSpec:
    question = f"Plot y = {y} and label its turning points and symmetry axis."
    curve: dict[str, object] = {"item": "curve", "name": "f", "y": y}
    if restricted:
        question = f"Plot y = {y} for 0 <= x <= 5 and label its turning points and symmetry axis."
        curve["domain"] = ["0", "5"]
    points = {"item": "points", "of": "f", "show": ["extrema", "symmetry"]}
    fence = drawn_fence(json.dumps({"kind": "plot", "items": [curve, points]}), [question], working)
    assert fence
    return PlotGraphSpec.model_validate_json(fence.split("\n", 1)[1].rsplit("\n```", 1)[0])


@pytest.mark.parametrize(
    ("y", "h", "k"),
    [("(x-2)^2 - 3", 2, -3), ("-x^2 - 6x - 5", -3, 4), ("(2x-1)^2", 0.5, 0), ("(x+1)^4", -1, 0)],
)
def test_verified_symmetry_axis_and_vertex(y: str, h: float, k: float) -> None:
    graph = _features(y, f"Vertex $({h}, {k})$, axis $x = {h}$.")
    (line,) = graph.lines
    assert line.start[0] == line.end[0] == h and line.label
    assert any((p.x, p.y) == (h, k) and p.label for p in graph.points)


def test_symmetry_needs_the_whole_curve_to_reflect() -> None:
    assert not _features("x^4 + x", "Axis x = 0.").lines
    assert not _features("(x-2)^2", "Axis x = 2.", restricted=True).lines


@pytest.mark.parametrize("working", ["", "Vertex (5, 9), axis x = 5."])
def test_invented_or_missing_work_cannot_supply_a_label(working: str) -> None:
    graph = _features("(x-2)^2 - 3", working)
    assert not any(p.label for p in graph.points)
    assert not any(line.label for line in graph.lines)
