"""The area a drawing of an earlier problem shades (``graph_followup.drawn_area``) and the
plot that shades it (``block.graph_area``)."""

from __future__ import annotations

import pytest

from app.modules.math.fence import validate_math_fences_worker
from app.modules.math.match.scan import prepare
from app.modules.math.schemas import GraphArea, MathIntent
from app.modules.math.tool_check import _integrates_the_gap
from app.modules.math.tools import extract_math_intent
from app.modules.math.tools.block.graph_area import shaded_area
from app.modules.math.tools.extractors.calculus_applications import area_question_region
from app.modules.math.tools.graph_followup import area_of, drawn_area
from app.modules.math.tools.prompt import read_math_request
from app.services.solving import VerifiedMathBlock

_AREA = "random math q: whats the area under y = 3x^2 from 0 to 2"


@pytest.mark.parametrize(
    "problem, area",
    [
        (_AREA, GraphArea(curve="3x^2", start="0", end="2")),
        ("integrate x^2 from 0 to 1", GraphArea(curve="x^2", start="0", end="1")),
        (
            "area between x=1 and x=4 under y = x^2 + 1",
            GraphArea(curve="x^2 + 1", start="1", end="4"),
        ),
        (
            "find the area between y = x^2 and y = x",
            GraphArea(curve="x^2", other="x", start="0", end="1"),
        ),
        ("integrate 3x^2", None),
        ("integrate e^(-x) from 0 to infinity", None),
        ("average value of x^2 from 0 to 3", None),
        ("solve x^2 - 4 = 0", None),
    ],
)
def test_area_of_reads_only_an_area_between_limits(problem: str, area: GraphArea | None) -> None:
    assert area_of(extract_math_intent(problem)) == area


def test_drawn_area_is_the_drawn_problems_alone() -> None:
    area = GraphArea(curve="3x^2", start="0", end="2")
    # "graph it" draws the last line that draws anything; it shades only the line just asked.
    assert drawn_area("graph it", [_AREA], rewritten=False) == area
    assert drawn_area("graph it", [_AREA, "thanks"], rewritten=False) is None
    # Limits the user has since changed, answered by the model: no stale area claimed.
    changed = ["integrate x^2 from 0 to 2", "what about from 1 to 3?"]
    assert drawn_area("graph it", changed, rewritten=False) is None
    assert drawn_area("graph it", [_AREA, "graph y = sin(x)"], rewritten=False) is None
    # A follow-up's rewrite of the problem a model read as "it".
    assert drawn_area("graph 3x^2", [_AREA], rewritten=True) == area
    # A rewrite that draws something else, and a line typed with its own curve, shade nothing.
    assert drawn_area("graph sin(x)", [_AREA], rewritten=True) is None
    assert drawn_area("graph 3x^2", [_AREA], rewritten=False) is None


def test_an_area_across_a_pole_keeps_the_plain_graph() -> None:
    assert shaded_area(GraphArea(curve="1/x^2", start="-1", end="1")) is None


def test_a_signed_integral_shades_each_side_of_the_axis() -> None:
    shaded = shaded_area(GraphArea(curve="x^3 - x", start="-1", end="2"))
    assert shaded is not None
    spec, caption = shaded
    assert len(spec.regions) == 3
    assert {region.color for region in spec.regions} == {0, 2}
    assert "from $x = -1$ to $x = 2$" in caption


def _read_drawing(*priors: str) -> MathIntent | None:
    """The graph reading "graph it" gets after ``priors``, as maths reads the turn."""
    return read_math_request(
        "graph it",
        has_image_attachment=False,
        image_math_extract=None,
        needs_math=None,
        prior_user_messages=list(priors),
    ).intent


def test_a_changed_problem_since_keeps_the_plain_curve() -> None:
    intent = _read_drawing("integrate x^2 from 0 to 2", "what about from 1 to 3?")
    assert intent is not None and intent.kind == "graph" and intent.graph_area is None


@pytest.mark.parametrize(
    "problem, shaded",
    [
        (_AREA, True),
        ("find the area between y = x^2 and y = x", True),
        # The x-axis written as y = 0 is drawn, and is no curve of the area's.
        ("find the area between y = x^2 - 4 and y = 0", True),
        # Both curves of the area, the second named in no "y = …" the drawing reads.
        ("find the area between y = x^2 and y = 2x from x=0 to x=2", True),
        # The drawing is another curve than the area's: its own graph, unshaded.
        ("what is the slope of y = 3x + 1 and the area under y = x^2 from 0 to 2", False),
        # The drawing holds a curve the area does not bound: both curves, unshaded.
        ("Given y = x^2 and y = 2x, integrate x^2 from 0 to 2", False),
    ],
)
def test_the_area_rides_only_a_drawing_of_its_own_edges(problem: str, shaded: bool) -> None:
    intent = _read_drawing(problem)
    assert intent is not None and intent.kind in {"graph", "graph_pair"}
    assert (intent.graph_area is not None) is shaded


@pytest.mark.parametrize(
    "question, region",
    [
        ("area under y = x^2 from 0 to 2", ("x^2", "0", "0", "2")),
        ("area between x=1 and x=4 under y = x^2 + 1", ("x^2 + 1", "0", "1", "4")),
        # "bounded by" one curve: the between-reader reads no two curves, the under-reader
        # reads it whole, as the extractor does.
        ("area bounded by y = x^2 from 0 to 2", ("x^2", "0", "0", "2")),
        ("area between y = x^2 and y = x", ("x^2", "x", "0", "1")),
        # Two intervals, one in the lead: no one region.
        ("From 0 to 1, find the area between x=2 and x=3 under y=x^2", None),
        ("area between x=1 and x=4 under y = x^2 from 0 to 2", None),
    ],
)
def test_area_question_region_reads_the_regions_the_extractor_reads(
    question: str, region: tuple[str, str, str, str] | None
) -> None:
    cleaned = prepare(question)
    assert cleaned is not None and area_question_region(cleaned) == region
    intent = extract_math_intent(question)
    read = intent is not None and intent.integral_lower is not None
    assert read is (region is not None)


@pytest.mark.parametrize(
    "expr, lower, upper, question, held",
    [
        ("x^2", "0", "2", "area bounded by y = x^2 from 0 to 2", True),
        ("x^2", "1", "2", "area bounded by y = x^2 from 0 to 2", False),
        ("x^2 + 1", "1", "4", "area between x=1 and x=4 under y = x^2 + 1", True),
        ("x^2", "2", "3", "From 0 to 1, find the area between x=2 and x=3 under y=x^2", False),
    ],
)
def test_a_tool_integral_is_held_to_the_region_read(
    expr: str, lower: str, upper: str, question: str, held: bool
) -> None:
    assert _integrates_the_gap(expr, lower, upper, question) is held


def _plot_block() -> VerifiedMathBlock:
    shaded = shaded_area(GraphArea(curve="3x^2", start="0", end="2"))
    assert shaded is not None
    return VerifiedMathBlock(text="graph", canonical_fence=shaded[0].model_dump())


_MODEL_CURVE = '{"type":"function","expr":"3x^2","x_min":-3,"x_max":3,"points":[[0,0],[1,3]]}'


def test_the_plot_takes_the_place_of_the_models_own_curve() -> None:
    reply = f"Here it is.\n\n```graph\n{_MODEL_CURVE}\n```\n\nThe shaded part is 8."
    checked = validate_math_fences_worker(reply, _plot_block())
    assert _MODEL_CURVE not in checked
    assert checked.index('"type":"plot"') < checked.index("The shaded part is 8.")
    assert checked.count("```graph") == 1


def test_an_unclosed_curve_is_replaced_by_the_plot_in_place() -> None:
    """A curve the model left open before its next block: the plot stands where it began,
    above that block, never appended under it."""
    reply = (
        'Here it is.\n\n```graph\n{"type":"function","expr":"3x^2","points":[[0,0],\n'
        "```python\nprint(8)\n```\n"
    )
    checked = validate_math_fences_worker(reply, _plot_block())
    assert checked.count("```graph") == 1
    assert checked.index('"type":"plot"') < checked.index("```python")


_MODEL_LINE = '{"type":"vertical","x":2,"expr":"x = 2","points":[[2,-10],[2,10]]}'


def test_the_plot_stands_in_once_and_never_for_a_line() -> None:
    """The model's curve and its line x = 2, or its curve twice: one plot, where the first
    curve was; the line is no copy of the plot."""
    for second in (_MODEL_LINE, _MODEL_CURVE):
        reply = (
            f"The curve.\n\n```graph\n{_MODEL_CURVE}\n```\n\nIts right edge.\n\n"
            f"```graph\n{second}\n```\n\nDone."
        )
        checked = validate_math_fences_worker(reply, _plot_block())
        assert checked.count("```graph") == 1, second
        assert checked.index('"type":"plot"') < checked.index("Its right edge.")


def test_a_line_alone_is_no_plot_in_its_place() -> None:
    reply = f"Its right edge.\n\n```graph\n{_MODEL_LINE}\n```\n\nDone."
    checked = validate_math_fences_worker(reply, _plot_block())
    # The line goes; the plot is the turn's own picture, under the reply.
    assert checked.count("```graph") == 1
    assert checked.index("Done.") < checked.index('"type":"plot"')


def test_an_unclosed_curve_after_the_plot_adds_no_copy() -> None:
    reply = (
        f"```graph\n{_MODEL_CURVE}\n```\n\nAgain:\n\n"
        '```graph\n{"type":"function","expr":"3x^2","points":[[0,0],'
    )
    checked = validate_math_fences_worker(reply, _plot_block())
    assert checked.count("```graph") == 1
