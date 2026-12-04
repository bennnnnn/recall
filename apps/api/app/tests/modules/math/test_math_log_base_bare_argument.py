"""A logarithm with a written base takes one bare letter as its argument (stem-math-a#92, 2026-12-03).

"Graph y = 2^x and y = log₂ x on the same axes" drew only 2^x: "log₂ x" parsed as nothing,
so the question wrote no log curve and the reply's was dropped as one it never asked for.
``log₂(x)`` parsed; the same logarithm without brackets did not. Only one letter is read
bare: every wider reading a review tried ("log_2 8!", "log_10 1e-3", "log_2 x dx") found a
wrong checked answer, and those still decline, as on main.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from sympy import Symbol, log

from app.core.config import Settings
from app.modules.math.drawing.build import drawn_fence
from app.modules.math.schemas.plot import PlotGraphSpec
from app.modules.math.solve import SolveServiceError, parse_expression
from app.services.subjects.dispatch import build_subject_augmentation

x = Symbol("x")
_SETTINGS = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("log₂ x", log(x) / log(2)),
        ("log_2 x", log(x) / log(2)),
        ("log_{2} x", log(x) / log(2)),
        ("\\log_2 x", log(x) / log(2)),
        ("log₁₀ x", log(x) / log(10)),
        ("log_3 x + 1", log(x) / log(3) + 1),
        ("2 log_2 x", 2 * log(x) / log(2)),
        ("log_2(x - 1)", log(x - 1) / log(2)),
        # One quotient, never a factor another operator splits off (review of #2805).
        ("1/log_2 x", log(2) / log(x)),
        ("6/log_2 x", 6 * log(2) / log(x)),
        ("log_2 x/2", log(x) / (2 * log(2))),
        ("(log_2 x)^2", (log(x) / log(2)) ** 2),
    ],
)
def test_a_written_base_takes_one_bare_letter(written: str, expected: object) -> None:
    assert parse_expression(written) == expected


@pytest.mark.parametrize(
    "written",
    [
        "log_2",
        "log_2 ",
        # Anything but one letter declines, as on main (reviews of #2805).
        "log_2 8! - 1",
        "log_10 1e-3",
        "log_2 8",
        "log_2 2x",
        "log_2 x^2",
        "log_2 x e^x",
        "log_2 x dx",
        "log_2 x (x+1)",
        "log_2 x(x+1)",
        "log_2 x log_2 4",
        "log_2 x y",
        # A letter glued to the base: "log_{2}8x" flattens to "log_28x", base 28 (review).
        "log_2x",
        "log_28x",
        "log_{2}8x",
        "log₂3x",
    ],
)
def test_anything_but_one_letter_still_declines(written: str) -> None:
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


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("log_2 x = 5", "x = 32"),
        ("Solve log₂ x = 5", "x = 32"),
        ("Solve 1/log_2 x = 1", "x = 2"),
        ("Solve 6/log_2 x = 2", "x = 8"),
    ],
)
def test_an_equation_reads_the_whole_logarithm(text: str, answer: str) -> None:
    """Once cut inside the name ("log_2 x" read as "2 x"), and so declined; now read whole."""
    verified = asyncio.run(build_subject_augmentation(text, _SETTINGS)).verified
    assert verified is not None and verified.canonical_answer == answer


@pytest.mark.parametrize(
    "text",
    [
        "Simplify log_2 8! - 1",
        "Evaluate log_10 1e-3",
        "what is log_2 8 times 3",
        "$\\int \\log_{2} x\\,dx$",
        "Differentiate log_2 x (x+1)",
        "Solve $\\log_{2}8x = 5$",
        "Solve log₂3x = 2",
    ],
)
def test_no_wrong_card_from_a_wider_reading(text: str) -> None:
    """Each was a wrong checked answer under a wider reading (reviews of #2805): now none, or
    the right one."""
    right = {
        "Simplify log_2 8! - 1": None,
        "Evaluate log_10 1e-3": "-3",
        "what is log_2 8 times 3": "9",
        "Solve $\\log_{2}8x = 5$": "x = 4",
        "Solve log₂3x = 2": "x = 4/3",
    }
    verified = asyncio.run(build_subject_augmentation(text, _SETTINGS)).verified
    shown = (verified and (verified.display_answer or verified.canonical_answer)) or ""
    assert "d x" not in shown and "ln(d" not in shown
    expected = right.get(text)
    if shown and text in right:
        assert expected is not None and expected in shown
