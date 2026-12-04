"""A logarithm with a written base takes a bare argument as ``ln x`` does (stem-math-a#92, 2026-12-03).

"Graph y = 2^x and y = log₂ x on the same axes" drew only 2^x: "log₂ x" parsed as nothing,
so the question wrote no log curve and the reply's was dropped as one it never asked for.
``log₂(x)`` parsed; the same logarithm without brackets did not.
"""

from __future__ import annotations

import json

import pytest
from sympy import Symbol, log

from app.modules.math.drawing.build import drawn_fence
from app.modules.math.schemas.plot import PlotGraphSpec
from app.modules.math.solve import SolveServiceError, parse_expression

x, y = Symbol("x"), Symbol("y")


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("log₂ x", log(x) / log(2)),
        ("log_2 x", log(x) / log(2)),
        ("log_{2} x", log(x) / log(2)),
        ("\\log_2 x", log(x) / log(2)),
        ("log₁₀ x", log(x) / log(10)),
        ("log_2 2x", log(2 * x) / log(2)),
        ("log_2 x^2", log(x**2) / log(2)),
        ("log_3 x + 1", log(x) / log(3) + 1),
        ("2 log_2 x", 2 * log(x) / log(2)),
        ("log_2 8", log(8) / log(2)),
        ("log_2(x - 1)", log(x - 1) / log(2)),
    ],
)
def test_a_written_base_takes_a_bare_argument(written: str, expected: object) -> None:
    assert parse_expression(written) == expected


@pytest.mark.parametrize("written", ["log_2", "log_2 "])
def test_a_base_with_no_argument_is_still_nothing(written: str) -> None:
    with pytest.raises(SolveServiceError):
        parse_expression(written)


def test_both_curves_are_drawn() -> None:
    description = json.dumps(
        {
            "kind": "plot",
            "items": [
                {"item": "curve", "name": "y", "y": "2^x"},
                {"item": "curve", "name": "y", "y": "log_2(x)"},
            ],
        }
    )
    fence = drawn_fence(description, ["Graph y = 2^x and y = log₂ x on the same axes"], "")
    assert fence is not None
    graph = PlotGraphSpec.model_validate_json(fence.split("\n", 1)[1].rsplit("\n```", 1)[0])
    assert len(graph.curves) == 2
