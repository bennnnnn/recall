"""Comparisons are server calculations, independent of the model's proposed samples."""

import json
import math

import pytest

from app.modules.math.drawing.build import drawn_fences
from app.modules.math.schemas.plot import PlotGraphSpec


def _plot(question: str, *ys: str, before: tuple[str, ...] = ()) -> PlotGraphSpec:
    items = [{"item": "curve", "name": f"f{i}", "y": y} for i, y in enumerate(ys)]
    body = json.dumps({"kind": "plot", "items": items})
    (fence,) = drawn_fences([body] if items else [], [question, *before], "")
    return PlotGraphSpec.model_validate_json(fence.splitlines()[1])


@pytest.mark.parametrize("proposed", [(), ("x^2",), ("x^2+10", "x^2-2")])
def test_every_requested_member_once_without_extra_model_offsets(proposed: tuple[str, ...]) -> None:
    spec = _plot("Plot y = x² + C for C = −2, −1, 0, 1, 2. Show all five curves.", *proposed)
    assert len({c.color for c in spec.curves}) == len(spec.curves) == 5
    offsets = []
    for curve in spec.curves:
        assert curve.label
        (points,) = curve.segments
        x, y = points[0]
        offsets.append(round(y - x * x, 3))
    assert sorted(offsets) == [-2, -1, 0, 1, 2]


def test_family_with_scaling_shares_the_stated_interval() -> None:
    spec = _plot("Graph f(x) = a sin(x) for a = 1, 2, 3 on -3 ≤ x ≤ 3.")
    assert len(spec.curves) == 3
    for a, curve in enumerate(spec.curves, 1):
        (points,) = curve.segments
        assert (points[0][0], points[-1][0]) == (-3, 3)
        for x, y in points:
            assert y == pytest.approx(a * math.sin(x), abs=0.00021)


@pytest.mark.parametrize("values", ["-2, 0, and 1/2", "{-2, 0, 1/2}"])
def test_zero_member_and_rational_assignment(values: str) -> None:
    spec = _plot(f"Graph y=k*x for k = {values}.")
    assert [c.segments[0][-1][1] / c.segments[0][-1][0] for c in spec.curves] == pytest.approx(
        [-2, 0, 0.5], abs=0.0002
    )


@pytest.mark.parametrize(
    "values", ["1, 2, junk", "1, 2, 3, 4, 5, 6", "1, 1/0", "1, 2t", "{1, 2", "1, 2, ..."]
)
def test_partial_or_invalid_list_cannot_create_a_graph(values: str) -> None:
    assert not drawn_fences([], [f"Graph y=a*x for a={values}."], "")


def test_taylor_completes_the_description_and_rejects_wrong_coefficients() -> None:
    q = "Find the Taylor polynomial of degree 4 for cos(2x) at 0 and show the graph next to cos(2x) for -1 ≤ x ≤ 1."
    spec = _plot(q, "cos(2x)", "1-2*x^2+7*x^4")
    assert len(spec.curves) == 2
    assert sorted(c.segments[0][-1][1] for c in spec.curves) == pytest.approx(
        [math.cos(2), -1 / 3], abs=0.0001
    )
    for curve in spec.curves:
        assert (curve.segments[0][0][0], curve.segments[-1][-1][0]) == (-1, 1)


def test_nonzero_center_and_natural_log_round_trip() -> None:
    spec = _plot("Plot the third-degree Taylor polynomial of ln(x) about 1 on [0.5, 1.5].")
    assert len(spec.curves) == 2
    assert sorted(c.segments[0][0][1] for c in spec.curves) == pytest.approx(
        [math.log(0.5), -2 / 3], abs=0.0001
    )


def test_nonanalytic_center_does_not_lose_a_valid_description() -> None:
    spec = _plot("Plot the Taylor polynomial of 1/x at 0 and graph 1/x.", "1/x")
    assert len(spec.curves) == 1 and len(spec.curves[0].segments) == 2


def test_family_inherits_one_sided_domain() -> None:
    plot = _plot("Graph y = a*x^2 for x >= 0. Use a = 1, 2, 3.")
    assert len(plot.curves) == 3
    for curve in plot.curves:
        assert curve.segments[0][0][0] == 0


def test_assignments_are_not_plot_bounds() -> None:
    plot = _plot("Graph y=a*x for a=[1,2].")
    assert plot.curves == _plot("Graph y=a*x for a=1,2.").curves
    assert all(c.segments[0][0][0] < 0 for c in plot.curves)


def test_generated_curves_can_meet() -> None:
    plot = _plot("Plot y=a*x+1 for a=1,2. Label their intersection.")
    assert {(p.x, p.y) for p in plot.points if p.label} == {(0, 1)}


def test_numeric_numerator_is_part_of_the_series() -> None:
    plot = _plot("Plot the Taylor polynomial of degree 3 for 1/(1-x) at 0 on [-0.5, 0.5].")
    assert sorted(c.segments[-1][-1][1] for c in plot.curves) == pytest.approx([1.875, 2])


def test_identical_members_keep_a_single_domain() -> None:
    (curve,) = _plot("Graph y=a^2*x for a=-1,1 on [0,2].").curves
    (segment,) = curve.segments
    assert (segment[0][0], segment[-1][0]) == (0, 2)


def test_family_preserves_removable_holes() -> None:
    plot = _plot("Graph y=a*x^2/x for a=1,2.")
    assert [len(c.segments) for c in plot.curves] == [2, 2]
    assert any(p.open and (p.x, p.y) == (0, 0) for p in plot.points)


def test_described_lines_and_generated_curves_share_one_plot() -> None:
    items = [{"item": "line", "name": name, "y": y} for name, y in (("f", "x+1"), ("g", "2*x+1"))]
    body = json.dumps({"kind": "plot", "items": items})
    question = "Plot y=a*x+1 for a=1,2. Label their intersection."
    (fence,) = drawn_fences([body], [question], "")
    plot = PlotGraphSpec.model_validate_json(fence.splitlines()[1])
    assert len(plot.curves) == 2 and not plot.lines
    assert {(p.x, p.y) for p in plot.points if p.label} == {(0, 1)}


def test_taylor_over_normalized_pi_interval() -> None:
    plot = _plot("Plot the Taylor polynomial of degree 3 for sin(x) at 0 for -π ≤ x ≤ π.")
    assert len(plot.curves) == 2
    for curve in plot.curves:
        (segment,) = curve.segments
        assert (segment[0][0], segment[-1][0]) == pytest.approx((-math.pi, math.pi), abs=0.0001)


def test_a_family_of_constants_is_horizontal_lines() -> None:
    plot = _plot("Graph y=a for a=1,2,3.")
    assert [{y for _, y in c.segments[0]} for c in plot.curves] == [{1}, {2}, {3}]


def test_a_shaded_interval_does_not_cut_the_curves() -> None:
    plot = _plot("Graph y=a*x for a=1,2. Shade between the curves from x=0 to x=2.")
    assert len(plot.curves) == 2 and all(c.segments[0][0][0] < 0 for c in plot.curves)


def test_bounds_beside_a_shading_clause_are_the_curves() -> None:
    plot = _plot("Graph y=a*x for a=1,2 on [0,3] and shade between the curves from x=0 to x=2.")
    assert [(c.segments[0][0][0], c.segments[-1][-1][0]) for c in plot.curves] == [(0, 3), (0, 3)]


def test_a_taylor_source_keeps_its_hole() -> None:
    plot = _plot("Plot the Taylor polynomial of degree 2 for x^2/x+x^3 at 1 on [-1,2].")
    assert sorted(len(c.segments) for c in plot.curves) == [1, 2]
    assert any(p.open and (p.x, p.y) == (0, 0) for p in plot.points)


def test_members_meeting_far_away_are_marked_there() -> None:
    plot = _plot("Graph y=a*x+a^2 for a=10,20. Label their intersection.")
    assert {(p.x, p.y) for p in plot.points if p.label} == {(-30, -200)}
    assert plot.x_min < -30 and plot.y_min < -200


def test_a_follow_up_is_held_to_the_family_it_points_at() -> None:
    """The members check what the reply describes; a follow-up that describes nothing may ask
    for another graph ("graph its derivative"), and draws none of them."""
    family = ("Graph y=a*x for a=1,2,3.",)
    assert len(_plot("Now graph it.", "x", "2*x", "3*x", before=family).curves) == 3
    older = (*family, "Graph y=x^2.")
    assert len(_plot("Now graph it.", "x", "2*x", "3*x", before=older).curves) == 3
    assert not drawn_fences([], ["Graph its derivative.", *family], "")
    assert len(_plot("Graph y=x^2+1.", "x^2+1", before=family).curves) == 1
