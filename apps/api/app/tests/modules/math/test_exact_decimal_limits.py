"""Three answers the exact-decimal and wrapper changes lost, found in review (2026-12-28)."""

import pytest

from app.modules.math.calculator.answer import calculate
from app.modules.math.response_intent import strip_math_response_wrappers
from app.modules.math.solve.school_ops import evaluate_arithmetic
from app.modules.math.tools.prompt import read_math_request


@pytest.mark.parametrize(
    ("expression", "start"),
    [
        ("0.9^1000", "1.747871251"),
        ("1.05^1000", "1.546318920"),
        ("exp(-80.5)", "1.094697702"),
        ("sqrt(2)/10^40", "1.41421"),
    ],
)
def test_a_very_small_or_large_power_is_neither_zero_nor_whole(expression, start):
    answer = evaluate_arithmetic(expression)
    assert answer.startswith(start)
    assert r"\cdot 10^" in answer


@pytest.mark.parametrize("expression", ["log(0.1)+1", "(log(0.1)+1)*pi", "sqrt(0.5)^2-0.5"])
def test_terms_that_cancel_are_zero(expression):
    assert evaluate_arithmetic(expression) == "0"


@pytest.mark.parametrize(
    ("asked", "task"),
    [
        ("Step by step verify 2x+3=7", "2x+3=7"),
        ("Show your work check 12*12", "12*12"),
        ("Show your work.2x+3=7", "2x+3=7"),
    ],
)
def test_words_after_a_wrapper_are_read_as_at_the_start(asked, task):
    assert strip_math_response_wrappers(asked) == task


@pytest.mark.parametrize(
    "claim", ["Cos(0) = 1", "Is Cos(0) = 1?", "Exp(0) = 1", "Sin 0 = 0", "Tan(0) = 0", "cos(0) = 1"]
)
def test_a_capitalised_function_is_no_unknown(claim):
    request = read_math_request(
        claim,
        has_image_attachment=False,
        image_math_extract=None,
        needs_math=None,
        prior_user_messages=None,
    )
    assert request.intent is None or request.intent.kind not in ("equation", "inequality")


def test_three_long_roots_are_shown_without_their_decimals():
    answer = calculate("x^{3}-3x+1=0")
    assert answer is not None
    assert answer.latex.count("x =") == 3
    assert r"\approx" not in answer.latex
