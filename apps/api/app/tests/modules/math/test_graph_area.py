"""The area a drawing of an earlier problem shades (``graph_followup.drawn_area``) and the
plot that shades it (``block.graph_area``)."""

from __future__ import annotations

import pytest

from app.modules.math.schemas import GraphArea
from app.modules.math.tools import extract_math_intent
from app.modules.math.tools.block.graph_area import shaded_area
from app.modules.math.tools.graph_followup import area_of, drawn_area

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
    # "graph it" draws the last line that draws anything.
    assert drawn_area("graph it", [_AREA], rewritten=False) == area
    assert drawn_area("graph it", [_AREA, "thanks"], rewritten=False) == area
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
