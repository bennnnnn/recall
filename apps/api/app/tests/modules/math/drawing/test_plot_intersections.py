"""Coordinate marks belong to both drawn domains, for every notation."""

import pytest

from app.tests.modules.math.drawing.test_plot_review import _curve, _plot


@pytest.mark.parametrize("lhs", ["(a) f(x)", "1) y", "(ii) g(x)"])
def test_a_part_label_does_not_multiply_the_left_side(lhs: str) -> None:
    assert _plot(f"Sketch {lhs} = x^2 - 4.", _curve("f", "x^2-4"))


@pytest.mark.parametrize("explicit", [False, True])
def test_both_domains_must_include_a_crossing(explicit: bool) -> None:
    items = [_curve("f", "x^2"), _curve("g", "x+2")]
    if explicit:
        items.append({"item": "points", "of": "f", "show": ["crossings"]})
    plot = _plot(
        "Graph f(x)=x^2 for x<0; g(x)=x+2 for x>0. Mark any intersections.",
        *items,
    )
    assert plot and len(plot.curves) == 2
    assert all(p.x == 0 and p.open for p in plot.points)


def test_named_functions_have_the_same_intersection_window_as_equations() -> None:
    plot = _plot(
        "Graph f(x)=2x-198 and g(x)=102-x. Label their intersection.",
        _curve("f", "2x-198"),
        _curve("g", "102-x"),
        reply="They meet at (100, 2).",
    )
    assert plot and plot.x_min < 100 < plot.x_max
    assert any((p.x, p.y) == (100, 2) and p.label for p in plot.points)


@pytest.mark.parametrize("reply, label", [("", True), ("The solution is (4, 7).", False)])
def test_graph_only_crossing_comes_from_the_equations(reply: str, label: bool) -> None:
    plot = _plot(
        "Graph f(x)=2x-198 and g(x)=102-x. Label their intersection.",
        _curve("f", "2x-198"),
        _curve("g", "102-x"),
        {"item": "axes", "x": "x", "y": "y"},
        {"item": "point", "at": ["4", "7"]},
        reply=reply + '\n```graph\n{"type":"function","points":[[100,2]]}\n```',
    )
    assert plot
    (point,) = plot.points
    assert (point.x, point.y) == (100, 2)
    assert bool(point.label) is label


def test_graph_only_crossing_labels_survive_a_shaded_region() -> None:
    plot = _plot(
        "Graph y=x^2-4 and y=2x-1. Label the intersections and shade the region between.",
        _curve("f", "x^2-4"),
        {"item": "line", "name": "g", "y": "2x-1"},
        {"item": "points", "of": "f", "show": ["crossings", "intercepts"]},
        {"item": "shade", "between": ["f", "g"], "from": "-1", "to": "3"},
    )
    assert plot and plot.regions
    assert {(p.x, p.y) for p in plot.points if p.label} == {(-1, -3), (3, 5)}
