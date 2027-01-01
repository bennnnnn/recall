"""A requested count fixes the view of an unbounded sinusoid."""

import json
import math

import pytest

from app.modules.math.drawing.build import drawn_fence
from app.modules.math.schemas.plot import PlotGraphSpec


def _graph(formula: str, ask: str) -> PlotGraphSpec:
    item = {"item": "curve", "name": "f", "y": formula}
    body = json.dumps({"kind": "plot", "items": [item]})
    fence = drawn_fence(body, [f"Plot y = {formula} {ask}."], "")
    assert fence
    return PlotGraphSpec.model_validate_json(fence.splitlines()[1])


@pytest.mark.parametrize(
    ("formula", "ask", "cycles", "frequency"),
    [
        ("2*sin(3*x)", "for two complete cycles", 2, 3),
        ("cos(2*x+1)", "over 3 periods", 3, 2),
        ("4-2*cos(x/2)", "for one full cycle", 1, 0.5),
        ("sin(5*x)", "for the first 4 oscillations", 4, 5),
        ("sin(x)", "for two cycles and mark the intercepts", 2, 1),
        ("sin(x)", "for two cycles, marking all turning points", 2, 1),
    ],
)
def test_closed_cycles(formula: str, ask: str, cycles: int, frequency: float) -> None:
    spec = _graph(formula, ask)
    assert spec.x_max - spec.x_min == pytest.approx(math.tau * cycles / frequency)
    points = spec.curves[0].segments[0]
    assert points[0][1] == pytest.approx(points[-1][1], abs=1e-4)


@pytest.mark.parametrize(
    ("formula", "ask"),
    [
        ("cos(x)", "for 0 cycles"),
        ("cos(x)", "for 2.5 cycles"),
        ("cos(x)", "for two cycles or three periods"),
        ("cos(x)", "for 3 periods starting at a different point"),
        ("cos(x)", "for two cycles and a half"),
        ("cos(x)", "for two cycles, showing it from a peak"),
        ("cos(x)+sin(2*x)", "for two cycles"),
        ("x*cos(2*x)", "for 3 periods"),
        ("sin(x^2)", "over one cycle"),
    ],
)
def test_do_not_guess_a_period_or_start(formula: str, ask: str) -> None:
    plain = _graph(formula, "")
    requested = _graph(formula, ask)
    assert (requested.x_min, requested.x_max) == (plain.x_min, plain.x_max)


def test_requested_axis_origin_is_preserved() -> None:
    graph = _graph("cos(x)", "for 3 periods starting at x = 5")
    assert graph.x_min == 5
    assert graph.x_max == pytest.approx(5 + 3 * math.tau)


def test_curve_marks_use_the_requested_interval() -> None:
    body = json.dumps(
        {
            "kind": "plot",
            "items": [
                {"item": "curve", "name": "f", "y": "cos(2*x+1)"},
                {"item": "points", "of": "f", "show": ["intercepts"]},
            ],
        }
    )
    fence = drawn_fence(body, ["Plot y = cos(2x+1) over 3 periods."], "")
    assert fence
    spec = PlotGraphSpec.model_validate_json(fence.splitlines()[1])
    assert spec.x_min == pytest.approx(-0.5)
    assert spec.x_max == pytest.approx(3 * math.pi - 0.5)
    roots = sorted(p.x for p in spec.points if abs(p.y) < 1e-5)
    assert roots == pytest.approx([(2 * k + 1) * math.pi / 4 - 0.5 for k in range(6)], abs=0.001)


def test_a_cycle_that_starts_on_a_peak_shows_its_whole_height() -> None:
    graph = _graph("cos(x-1)", "over one cycle")
    assert graph.y_min < -1 and graph.y_max > 1
