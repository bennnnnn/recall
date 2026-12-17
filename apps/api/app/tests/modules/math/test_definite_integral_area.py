"""A definite integral's block draws its area shaded under its curve (``block.graph_area``):
the server's own curve and limits, appended under the reply, the card unchanged."""

from __future__ import annotations

import json

import pytest

from app.core.config import get_settings
from app.modules.math.fence import validate_math_fences_worker
from app.modules.math.figure.substitutes import verified_picture
from app.modules.math.schemas.plot import PlotGraphSpec
from app.modules.math.tools import extract_math_intent
from app.modules.math.tools.block import _build_verified_block
from app.services.solving import VerifiedMathBlock


def _block(problem: str) -> VerifiedMathBlock:
    intent = extract_math_intent(problem)
    assert intent is not None
    block = _build_verified_block(intent, get_settings())
    assert block is not None
    return block


def _plots(block: VerifiedMathBlock) -> list[PlotGraphSpec]:
    specs = [block.canonical_fence, *block.canonical_fences]
    return [
        PlotGraphSpec.model_validate(spec)
        for spec in specs
        if isinstance(spec, dict) and spec.get("type") == "plot"
    ]


def test_a_definite_integral_shades_its_area_between_its_limits() -> None:
    block = _block("integrate 2x + 1 from 1 to 3")
    assert block.canonical_answer == "10"
    (plot,) = _plots(block)
    (region,) = plot.regions
    xs = [x for x, _ in region.points]
    assert min(xs) == pytest.approx(1) and max(xs) == pytest.approx(3)
    assert region.color == 0
    assert plot.x_min < 1 and plot.x_max > 3
    # The model is told the graph comes, so it draws none of its own; the figure read is
    # not asked for another picture of the same turn.
    assert "The app draws this graph under the reply" in block.text
    assert verified_picture(block)


def test_an_area_below_the_axis_is_shaded_in_its_own_colour() -> None:
    block = _block("integrate x^2 - 1 from -1 to 2")
    assert block.canonical_answer == "0"
    (plot,) = _plots(block)
    assert {region.color for region in plot.regions} == {0, 2}
    assert "The part below the x-axis is shaded in another colour" in block.text


@pytest.mark.parametrize(
    "problem",
    [
        "integrate 3x^2",
        "differentiate x^3",
        "integrate e^(-x) from 0 to infinity",
        "limit of sin(x)/x as x -> 0",
    ],
)
def test_other_calculus_draws_no_area(problem: str) -> None:
    block = _block(problem)
    assert _plots(block) == []
    assert "Verified graph" not in block.text


def test_an_area_across_a_pole_draws_nothing() -> None:
    """A convergent integral across a pole has its card and no picture: the plot never shades
    a region across a pole."""
    block = _block("integrate 1/sqrt(|x|) from -1 to 1")
    assert block.canonical_answer == "4"
    assert _plots(block) == []
    assert "Verified graph" not in block.text


def test_the_graph_lands_under_a_model_reply_once() -> None:
    block = _block("integrate 2x + 1 from 1 to 3")
    reply = "**Answer**\n\n```answer\n10\n```"
    checked = validate_math_fences_worker(reply, block)
    assert checked.count("```graph") == 1
    assert checked.index("```answer") < checked.index("```graph")
    body = checked.split("```graph\n", 1)[1].split("\n```", 1)[0]
    assert json.loads(body)["type"] == "plot"
    # The model's own curve of it is the server's plot, never a second graph.
    curve = '{"type":"function","expr":"2x + 1","points":[[1,3],[3,7]]}'
    drew = validate_math_fences_worker(f"{reply}\n\n```graph\n{curve}\n```", block)
    assert drew.count("```graph") == 1 and '"type":"plot"' in drew


def test_just_the_answer_shows_no_graph() -> None:
    from dataclasses import replace

    from app.modules.math.response_intent import classify_math_response_intent

    block = _block("integrate 2x + 1 from 1 to 3")
    only = replace(
        block,
        response_intent=classify_math_response_intent(
            "just the answer: integrate 2x + 1 from 1 to 3"
        ),
    )
    assert only.response_intent is not None and only.response_intent.mode == "answer_only"
    assert "```graph" not in validate_math_fences_worker("```answer\n10\n```", only)


def test_an_integral_keeps_its_table_and_one_shaded_graph() -> None:
    block = _block("integrate 2x + 1 from 1 to 3")
    table = "| x | y |\n|---|---|\n| 1 | 3 |"
    curves = [
        f'```graph\n{{"type":"function","expr":"{expr}","points":[[1,3],[3,7]]}}\n```'
        for expr in ("2*x+1", "x+2")
    ]
    checked = validate_math_fences_worker("\n\n".join([table, *curves]), block)
    assert checked.count("```graph") == 1
    assert table in checked


def test_reversed_limits_do_not_claim_negative_area_below_the_axis() -> None:
    block = _block("integrate x^2 - 1 from 1 to -1")
    assert block.canonical_answer == r"\frac{4}{3}"
    assert "counts it as negative" not in block.text


def test_a_double_integral_does_not_render_only_the_inside_integral() -> None:
    block = _block("double integral of x*y from x=0 to 1 and y=0 to 1")
    assert block.canonical_answer == r"\frac{1}{4}"
    assert block.direct_reply is None
