"""A logarithm with a written base takes a bare argument as ``ln x`` does (stem-math-a#92, 2026-12-03).

"Graph y = 2^x and y = log₂ x on the same axes" drew only 2^x: "log₂ x" parsed as nothing,
so the question wrote no log curve and the reply's was dropped as one it never asked for.
``log₂(x)`` parsed; the same logarithm without brackets did not.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from sympy import Rational, Symbol, log

from app.core.config import Settings
from app.modules.math.drawing.build import drawn_fence
from app.modules.math.schemas.plot import PlotGraphSpec
from app.modules.math.solve import SolveServiceError, parse_expression
from app.services.subjects.dispatch import build_subject_augmentation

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
        # One quotient, never a factor another operator splits off (review of #2805).
        ("1/log_2 x", log(2) / log(x)),
        ("6/log_2 x", 6 * log(2) / log(x)),
        ("log_2 x/2", log(x) / (2 * log(2))),
        ("(log_2 x)^2", (log(x) / log(2)) ** 2),
        # One "*" ends it, as any operator does; "**" is a power (review of #2805, round 2).
        ("log_2 8 * 3", 3 * log(8) / log(2)),
        ("log_2 x**2", log(x**2) / log(2)),
    ],
)
def test_a_written_base_takes_a_bare_argument(written: str, expected: object) -> None:
    assert parse_expression(written) == expected


@pytest.mark.parametrize(
    "written",
    [
        "log_2",
        "log_2 ",
        # A power on a later factor: read by SymPy as nothing for "ln x e^x" too, never
        # as log_2(x e^x) (review of #2805, round 2).
        "log_2 x e^x",
        "log_2 x x^2",
        # One unspaced run: a word, a differential or a bracket after it declines, as
        # SymPy declines "ln x (x+1)" (review of #2805, round 3).
        "log_2 x dx",
        "log_2 x (x+1)",
        "log_2 x(x+1)",
        "log_2 x log_2 4",
        "log_2 x y",
    ],
)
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


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("log_2 x = 5", "x = 32"),
        ("Solve log₂ x = 5", "x = 32"),
        ("log_2 x + log_2 4 = 5", "x = 8"),
        ("Solve 1/log_2 x = 1", "x = 2"),
        ("Solve 6/log_2 x = 2", "x = 8"),
        ("Solve log_2 x ≤ 3", r"0 < x \le 8"),
    ],
)
def test_an_equation_reads_the_whole_logarithm(text: str, answer: str) -> None:
    """Once cut inside the name ("log_2 x" read as "2 x"), and so declined; now read whole."""
    settings = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)
    verified = asyncio.run(build_subject_augmentation(text, settings)).verified
    assert verified is not None and verified.canonical_answer == answer


def test_a_sum_of_reciprocal_logarithms_is_its_value() -> None:
    """1/log_2 8 + 1/log_8 8 = 1/3 + 1 (review of #2805: it read 12 ln² 2)."""
    assert parse_expression("1/log_2 8 + 1/log_8 8").equals(Rational(4, 3))


def test_a_times_ends_the_logarithm() -> None:
    """ "log_2 8 times 3" is 3·3 = 9, never log_2 24 (review of #2805, round 2)."""
    settings = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)
    verified = asyncio.run(build_subject_augmentation("what is log_2 8 times 3", settings)).verified
    shown = verified and (verified.display_answer or verified.canonical_answer)
    assert not shown or "9" in shown


_INDEFINITE = r"\frac{x \ln{\left(x \right)}}{\ln 2} - \frac{x}{\ln 2} + C"


@pytest.mark.parametrize(
    ("typed", "answer"),
    [
        ("$\\int \\log_{2} x\\,dx$", _INDEFINITE),
        ("\\int \\log_2 x \\, dx", _INDEFINITE),
        # [x ln x - x] / ln 2 from 1 to 2: (2 ln 2 - 1)/ln 2.
        ("$\\int_{1}^{2}\\log_{2}x\\,dx$", r"\frac{\ln 4 - 1}{\ln 2}"),
    ],
)
def test_the_keyboards_integral_never_takes_dx_into_the_logarithm(typed: str, answer: str) -> None:
    """The keyboard's integral of log_2 x was a checked x(ln(d x^2) - 2)/ln 2 + C: the dx
    was read into the logarithm (review of #2805, round 3)."""
    settings = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)
    verified = asyncio.run(build_subject_augmentation(typed, settings)).verified
    assert verified is not None
    assert answer in (verified.display_answer, verified.canonical_answer)
