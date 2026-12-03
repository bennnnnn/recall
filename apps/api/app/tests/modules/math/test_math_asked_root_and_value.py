"""A maths card answers what was asked, or the server stamps none (live STEM test, 2026-12-03).

- "What is the larger root of x²-5x+6=0?" (stem-math-a#27) and "what's the larger root of
  x² - 9x + 14 = 0?" (#94) were read as Newton's method from a default start: the checked
  card was "x ≈ 2", the smaller root, with ≈ on an exact 2, under working that found 3 and
  7, and "The verified answer is x ≈ 2" above it.
- "Solve 2x+1=7. What is x squared?" (#16) was cut into a solve and a question: the solve's
  x = 3 replaced the model's x² = 9 card.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.core.config import Settings
from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.math.fence import validate_math_fences
from app.modules.math.match.asked_operations import asks_value_of_expression
from app.modules.math.schemas import NewtonMethodInput
from app.modules.math.tools.block.algebra import _exact_root
from app.services.stem.answer_check import correction_line
from app.services.stem.answer_fence import VERIFIED_ANSWER_MARKER
from app.services.subjects.dispatch import build_subject_augmentation

_SETTINGS = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)


async def _verified(text: str) -> Any:  # a VerifiedMathBlock or None
    return (await build_subject_augmentation(text, _SETTINGS)).verified


@pytest.mark.parametrize(
    "text",
    [
        "What is the larger root of x²−5x+6=0?",
        "new one: what's the larger root of x² − 9x + 14 = 0?",
        "what is the smaller root of x^2 - 9x + 14 = 0",
        "what is the negative root of x^2 - 4 = 0",
        "Solve 2x+1=7. What is x squared?",
        "solve 2x+1=7, then what is x^2",
        "Solve 3x - 2 = 10. Find 2x + 1.",
    ],
)
async def test_an_asked_quantity_the_solve_does_not_give_gets_no_card(text: str) -> None:
    verified = await _verified(text)
    assert verified is None or not (verified.display_answer or verified.canonical_answer)


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("find the root of x^2-5x+6=0", r"x = 2 \text{ or } x = 3"),
        ("find the root of 2x-4=0", "x = 2"),
        ("Find x if 2x + 1 = 7", "x = 3"),
        ("Solve 2x+1=7. What is x?", "x = 3"),
    ],
)
async def test_the_roots_asked_are_solved_exactly(text: str, answer: str) -> None:
    verified = await _verified(text)
    assert verified is not None
    assert verified.display_answer == answer or verified.canonical_answer == answer
    assert verified.newton_input is None


async def test_a_named_newton_start_still_iterates() -> None:
    verified = await _verified("Find the root of x^3 - 2x - 5 = 0 near x = 2")
    assert verified is not None and verified.newton_input is not None
    assert verified.display_answer is not None and r"\approx" in verified.display_answer


@pytest.mark.parametrize(
    ("expr", "shown", "exact"),
    [("x**2 - 5*x + 6", "2", True), ("x**2 - 2", "1.41421", False)],
)
def test_newton_writes_approx_only_on_an_approximation(expr: str, shown: str, exact: bool) -> None:
    assert (
        _exact_root(NewtonMethodInput(expr=expr, variable="x", initial_guess=1.0), shown) is exact
    )


@pytest.mark.parametrize(
    ("text", "asks"),
    [
        ("Solve 2x+1=7. What is x squared?", True),
        ("solve 2x+1=7, then what is x^2", True),
        ("Calculate 2x if x + 1 = 3", True),
        ("Find x if 2x + 1 = 7", False),
        ("What is x? 2x+1=7", False),
        ("find the value of x in 3x + 2 = 11", False),
        ("find x² + 1 = 10", False),
        ("Solve x + y = 5 and x - y = 1. Find x and y.", False),
    ],
)
def test_a_value_of_an_expression_is_told_from_the_unknown(text: str, asks: bool) -> None:
    assert asks_value_of_expression(text, {"x", "y"}) is asks


def test_a_question_about_the_unknown_is_one_problem_with_its_equation() -> None:
    assert not plan_turn("Solve 2x+1=7. What is x squared?").multi
    assert plan_turn("Solve 3x = 12. Also, what's the capital of France?").multi


async def test_the_correction_line_names_no_internal_check() -> None:
    assert correction_line("x = 6") == "The correct answer is $x = 6$."
    verified = await _verified("solve 2x + 5 = 17")
    out = validate_math_fences("So $x = 7$.\n\n**Answer**\n\n$x = 7$", verified=verified)
    assert "verified answer" not in out
    assert f"```answer\n{VERIFIED_ANSWER_MARKER}\nx = 6\n```" in out
