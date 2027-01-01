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


@pytest.mark.parametrize("kind", ["line", "curve"])
def test_restricted_linear_equations_keep_their_intervals(kind: str) -> None:
    plot = _plot(
        "Graph x+y=2 for x between 0 and 1; x-y=4 for x between 0 and 1. Mark any intersections.",
        {"item": kind, "name": "f", "y": "2-x"},
        {"item": kind, "name": "g", "y": "x-4"},
    )
    assert plot and len(plot.curves) == 2
    for curve in plot.curves:
        xs = [x for seg in curve.segments for x, _ in seg]
        assert (min(xs), max(xs)) == (0, 1)
    assert all(0 <= p.x <= 1 for p in plot.points)


@pytest.mark.parametrize("first,second,x,y", [("x-98", "2", 100, 2), ("x", "1.001x-1", 1000, 1000)])
def test_distant_affine_crossing(first: str, second: str, x: int, y: int) -> None:
    plot = _plot(
        f"Graph f(x)={first} and g(x)={second}. Label their intersection.",
        _curve("f", first),
        _curve("g", second),
        reply=f"They meet at ({x}, {y}).",
    )
    assert plot and plot.x_min < x < plot.x_max and plot.y_min < y < plot.y_max
    assert any((p.x, p.y) == (x, y) and p.label for p in plot.points)


@pytest.mark.parametrize("explicit", [False, True])
def test_requested_axis_crossings_do_not_add_pair_intersections(explicit: bool) -> None:
    items = [_curve("f", "x^2-4"), _curve("g", "x+2")]
    if explicit:
        items.append({"item": "points", "of": "f", "show": ["intercepts"]})
    plot = _plot(
        "Graph y=x^2-4 and y=x+2. Mark only where each curve crosses the x-axis.",
        *items,
    )
    assert plot and len(plot.curves) == 2
    assert {(p.x, p.y) for p in plot.points} == {(-2, 0), (2, 0)}


@pytest.mark.parametrize("bounds", [{}, {"from": "-1", "to": "2"}])
def test_shade_requires_a_common_domain(bounds: dict[str, str]) -> None:
    plot = _plot(
        "Graph f(x)=x^2 for x<0; g(x)=x+2 for x>0. Label intersections and shade any enclosed region.",
        _curve("f", "x^2"),
        _curve("g", "x+2"),
        {"item": "shade", "between": ["f", "g"], **bounds},
    )
    assert plot and len(plot.curves) == 2 and not plot.regions
    assert all(p.x == 0 and p.open for p in plot.points)


@pytest.mark.parametrize("intro", ["", "### Graph", "Here is the graph:"])
def test_crossing_retains_its_label_when_also_an_intercept(intro: str) -> None:
    plot = _plot(
        "Graph y=x^2-1 and y=x-1. Label both intersections.",
        _curve("f", "x^2-1"),
        _curve("g", "x-1"),
        {"item": "points", "of": "f", "show": ["intercepts", "crossings"]},
        reply=intro,
    )
    assert plot and {(p.x, p.y) for p in plot.points if p.label} == {(0, -1), (1, 0)}


def test_pair_crossings_and_axis_marks_can_be_requested_together() -> None:
    plot = _plot(
        "Graph y=x^2-4 and y=x+2. Mark where the curves meet and where each crosses the x-axis.",
        _curve("f", "x^2-4"),
        _curve("g", "x+2"),
    )
    assert plot and {(p.x, p.y) for p in plot.points} == {(-2, 0), (2, 0), (3, 5)}


def test_mark_on_a_group_uses_the_checked_spans() -> None:
    plot = _plot(
        "Graph f(x)=(x+2)^2 for x<0; g(x)=x+2 for x>0. Mark the minimum.",
        _curve("sketch", pieces=[{"y": "(x+2)^2", "when": "x<0"}, {"y": "x+2", "when": "x>0"}]),
        {"item": "points", "of": "sketch", "show": ["extrema"]},
    )
    assert plot and (-2, 0) in {(p.x, p.y) for p in plot.points}


@pytest.mark.parametrize("lhs", ["xy", "ay", "xy(x)"])
def test_tail_of_a_product_is_not_a_definition(lhs: str) -> None:
    assert not _plot(f"Graph {lhs}=2.", _curve("f", "2"))


@pytest.mark.parametrize("end, shaded", [(2, False), (4, True)])
def test_three_edges_must_cover_their_own_corners(end: int, shaded: bool) -> None:
    plot = _plot(
        f"Graph x+y=2 for x between 0 and 4; x-y=4 for x between 0 and {end}. "
        "Shade any region enclosed by the two curves and the x-axis.",
        _curve("f", "2-x"),
        _curve("g", "x-4"),
        {"item": "shade", "between": ["f", "g", "x-axis"]},
    )
    assert plot and bool(plot.regions) is shaded


def test_grouped_affine_equations_keep_their_own_domains() -> None:
    plot = _plot(
        "Graph 2(x+y)=4 for x between 0 and 1; 2(x-y)=8 for x between 0 and 1. Label intersections.",
        _curve("f", "2-x"),
        _curve("g", "x-4"),
    )
    assert plot and len(plot.curves) == 2
    assert all(0 <= x <= 1 for c in plot.curves for segment in c.segments for x, _ in segment)
    assert not any(p.x == 3 for p in plot.points)


def test_fallback_uses_existing_graph_only_on_followup() -> None:
    from app.modules.math.drawing.build import drawn_fences
    from app.modules.math.schemas.plot import PlotGraphSpec

    for task, count in [
        ("Add x+y=2 and x-y=4 to the same graph.", 3),
        ("Graph x+y=2 and x-y=4.", 2),
    ]:
        (graph,) = drawn_fences([], [task, "Graph y=x^2"], "")
        assert len(PlotGraphSpec.model_validate_json(graph.splitlines()[1]).curves) == count


def test_isolating_y_transfers_and_reverses_bounds() -> None:
    graph = _plot(
        "Graph x=2-y for y between 0 and 1; x=y+4 for y between 0 and 1. Label intersections.",
        _curve("f", "2-x"),
        _curve("g", "x-4"),
    )
    assert graph and len(graph.curves) == 2
    assert {(c.segments[0][0][0], c.segments[-1][-1][0]) for c in graph.curves} == {(1, 2), (4, 5)}
    assert not any(p.x == 3 for p in graph.points)


@pytest.mark.parametrize(
    "question, expected",
    [
        ("Graph x+y=2 and x-y=4. Mark only where each line crosses the x-axis.", {(2, 0), (4, 0)}),
        ("Graph x-y=98 and y=2. Label their intersection.", {(100, 2)}),
    ],
)
def test_affine_fallback_marks_only_the_requested_targets(
    question: str, expected: set[tuple[int, int]]
) -> None:
    from app.modules.math.drawing.build import drawn_fences
    from app.modules.math.schemas.plot import PlotGraphSpec

    (graph,) = drawn_fences([], [question], "")
    spec = PlotGraphSpec.model_validate_json(graph.splitlines()[1])
    assert {(p.x, p.y) for p in spec.points} == expected


def test_triangle_corner_labels_come_from_the_checked_edges() -> None:
    graph = _plot(
        "Graph y=2-x and y=x-4. Label all intersections and shade the region enclosed by these lines and the x-axis.",
        _curve("f", "2-x"),
        _curve("g", "x-4"),
        {"item": "shade", "between": ["f", "g", "x-axis"]},
    )
    assert graph and graph.regions
    assert {(p.x, p.y) for p in graph.points if p.label} == {(2, 0), (3, -1), (4, 0)}


def test_y_intercepts_are_not_also_roots() -> None:
    graph = _plot(
        "Graph y=x^2-4 and y=x+2. Mark only their y-intercepts and intersections.",
        _curve("f", "x^2-4"),
        _curve("g", "x+2"),
    )
    assert graph and {(p.x, p.y) for p in graph.points} == {(0, -4), (0, 2), (-2, 0), (3, 5)}


@pytest.mark.parametrize("with_axis", [True, False])
def test_missing_shade_requires_a_unique_third_edge(with_axis: bool) -> None:
    q = "Graph y=2-x and y=x-4. Label all intersections and shade the region enclosed by these lines"
    graph = _plot(
        q + (" and the x-axis." if with_axis else "."), _curve("f", "2-x"), _curve("g", "x-4")
    )
    assert graph and bool(graph.regions) is with_axis


def test_sideways_samples_are_compared_in_their_original_order() -> None:
    import json

    from app.modules.math.figure.substitutes import without_drawn_substitutes

    graph = _plot(
        "Graph x=2-y for y between 0 and 1; x=y+4 for y between 0 and 1.",
        {"item": "curve", "name": "f", "x": "2-y"},
        {"item": "curve", "name": "g", "x": "y+4"},
    )
    assert graph
    ys = [i / 40 for i in range(41)]
    spec = {
        "type": "function",
        "variable": "y",
        "points": [[y, 2 - y] for y in ys],
        "points2": [[y, y + 4] for y in ys],
    }
    drawing = f"```graph\n{graph.model_dump_json()}\n```"
    for offset in (4, 7):
        spec["points2"] = [[y, y + offset] for y in ys]
        solver = f"```graph\n{json.dumps(spec)}\n```"
        out = without_drawn_substitutes(f"{solver}\n\n{drawing}")
        assert (solver in out) == (offset != 4)


def test_no_enclosure_from_a_separate_axis_task() -> None:
    q = "Graph y=2-x and y=x-4. Mark the x-axis crossings. Do not shade the enclosed triangle."
    graph = _plot(q, _curve("f", "2-x"), _curve("g", "x-4"))
    assert graph and not graph.regions


def test_bold_working_releases_verified_triangle_labels() -> None:
    plot = _plot(
        "Graph y=2-x and y=x-4. Label intersections and shade the triangle enclosed with the x-axis.",
        _curve("f", "2-x"),
        _curve("g", "x-4"),
        reply="The lines meet at **(3, -1)**. The roots of y=2-x and y=x-4 are **(2, 0)** and **(4, 0)**.",
    )
    assert plot and {(p.x, p.y) for p in plot.points if p.label} == {(2, 0), (3, -1), (4, 0)}


def test_output_bounds_apply_to_ordinary_affine_definitions() -> None:
    graph = _plot(
        "Graph y=x for y between 0 and 1; y=4-x for y between 0 and 1. Label intersections.",
        _curve("f", "x"),
        _curve("g", "4-x"),
    )
    assert graph and len(graph.curves) == 2
    assert {(c.segments[0][0][0], c.segments[-1][-1][0]) for c in graph.curves} == {(0, 1), (3, 4)}
    assert not any(p.x == 2 for p in graph.points)


def test_excluded_intersections_are_not_added() -> None:
    graph = _plot(
        "Graph y=x^2-4 and y=x+2. Do not mark their intersections.",
        _curve("f", "x^2-4"),
        _curve("g", "x+2"),
    )
    assert graph and not graph.points


def test_axis_label_task_cannot_replace_an_explicit_edge() -> None:
    graph = _plot(
        "Graph y=2-x and y=x-4. Shade the triangle enclosed by these lines and the line y=-2, and label the x-axis intercepts.",
        _curve("f", "2-x"),
        _curve("g", "x-4"),
    )
    assert graph and not graph.regions


def test_each_solver_curve_has_its_own_sampling_variable() -> None:
    import json

    from app.modules.math.figure.substitutes import without_drawn_substitutes

    graph = _plot("Graph x=y and y=2x+1.", _curve("f", "x"), _curve("g", "2*x+1"))
    assert graph
    xs = [i / 40 for i in range(41)]
    spec = {
        "type": "function",
        "variable": "y",
        "points": [[x, x] for x in xs],
        "variable2": "x",
        "points2": [[x, 2 * x + 1] for x in xs],
    }
    drawing = f"```graph\n{graph.model_dump_json()}\n```"
    solver = f"```graph\n{json.dumps(spec)}\n```"
    assert solver not in without_drawn_substitutes(f"{solver}\n\n{drawing}")


def test_a_line_of_another_slope_is_no_drawn_line_at_any_scale() -> None:
    import json

    from app.modules.math.figure.substitutes import without_drawn_substitutes

    for scale in (1, 100_000):
        graph = _plot(
            f"Graph y=x^2/{scale}, y=x/{scale} and y=2x/{scale}.",
            _curve("f", f"x^2/{scale}"),
            {"item": "line", "name": "g", "y": f"x/{scale}"},
        )
        assert graph
        drawing = f"```graph\n{graph.model_dump_json()}\n```"
        xs = [i / 40 for i in range(41)]
        for slope in (1, 2):
            spec = {
                "type": "function",
                "points": [[x, round(x * x / scale, 9)] for x in xs],
                "points2": [[x, round(slope * x / scale, 9)] for x in xs],
            }
            solver = f"```graph\n{json.dumps(spec)}\n```"
            out = without_drawn_substitutes(f"{solver}\n\n{drawing}")
            assert (solver in out) == (slope == 2)


@pytest.mark.parametrize(
    "opening, marked",
    [
        ("Without using a calculator, graph", True),
        ("Without marking the intersections, graph", False),
    ],
)
def test_an_opening_exclusion_ends_at_its_comma(opening: str, marked: bool) -> None:
    graph = _plot(
        f"{opening} y=x and y=2-x" + (" and label their intersection." if marked else "."),
        _curve("f", "x"),
        _curve("g", "2-x"),
    )
    assert graph and [(p.x, p.y) for p in graph.points] == ([(1, 1)] if marked else [])


def test_a_separate_exclusion_leaves_the_shading() -> None:
    graph = _plot(
        "Graph y=2-x and y=x-4. Shade the triangle enclosed by these lines and the x-axis. "
        "Do not label intersections.",
        _curve("f", "2-x"),
        _curve("g", "x-4"),
    )
    assert graph and graph.regions


@pytest.mark.parametrize("swap", [False, True])
def test_a_curve_with_a_hole_is_marked_where_it_meets_another(swap: bool) -> None:
    items = [_curve("f", "x+1"), _curve("g", "5-x")]
    graph = _plot(
        "Graph y=(x^2-1)/(x-1) and y=5-x. Label their intersection.",
        *(reversed(items) if swap else items),
    )
    assert graph and {(p.x, p.y) for p in graph.points if p.label} == {(2, 3)}
