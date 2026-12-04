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
from app.modules.math.schemas import NewtonMethodInput
from app.modules.math.tools.block.algebra import _exact_root
from app.modules.turn_reading.solution_asks import asks_more_than_the_unknowns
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
        # Review of #2779: no list of asks; anything asked of the unknown but itself.
        "Solve 2x+1=7. What is x to the power of 2?",
        "Solve 2x+1=7. What is the square of x?",
        "Solve 2x+1=7. Square the answer.",
        "Solve 2x+1=7. What is double x?",
        "Solve 2x+1=7. What is x times 3?",
        "Solve 2x+1=7. What is x in base 2?",
        "Solve 2x + 1 = 7. Is x even?",
        "Solve x+y=5 and x-y=1. What is xy?",
        "Solve x^2-5x+6=0. Which root is larger?",
        "Solve x+y=5, x-y=1. Find x - y.",
        "Find the larger of the two roots of x^2-5x+6=0",
        "Solve x^2-5x+6=0. Give the greater value of x.",
        "Solve x^2 - 5x + 6 = 0 for the larger x",
        "Find the root of x^2-5x+6=0 which is greater than 2.5",
        "Resuelve 2x+1=7. ¿Cuánto es x al cuadrado?",
        # "The root" of an equation with several real roots names none of them.
        "find the root of x^2-5x+6=0",
        "find the root of x^2 - 2 = 0 correct to 3 decimal places",
    ],
)
async def test_an_asked_quantity_the_solve_does_not_give_gets_no_card(text: str) -> None:
    verified = await _verified(text)
    assert verified is None or not (verified.display_answer or verified.canonical_answer)


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("find the root of 2x-4=0", "x = 2"),
        ("Find x if 2x + 1 = 7", "x = 3"),
        ("Solve 2x+1=7. What is x?", "x = 3"),
        ("Solve 2x+1=7, what is x", "x = 3"),
        ("find the roots of x^2-5x+6=0", r"x = 2 \text{ or } x = 3"),
        ("Solve x + y = 5 and x - y = 1", "x = 3, y = 2"),
    ],
)
async def test_the_unknowns_asked_keep_their_card(text: str, answer: str) -> None:
    verified = await _verified(text)
    assert verified is not None
    assert answer in (verified.display_answer, verified.canonical_answer)


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # One real root: "the root" is that one, worked numerically as before (review of #2779).
        ("Find the root of x^3 - 2x - 5 = 0 between 2 and 3", r"x \approx 2.09455"),
        ("Find the root of x^3 - 2x - 5 = 0 using bisection", r"x \approx 2.09455"),
        ("find the real root of x^3+x-1=0", r"x \approx 0.682328"),
        ("find a root of x^3 - x - 2 = 0", r"x \approx 1.52138"),
        ("find the root of x^5 - x - 1 = 0", r"x \approx 1.1673"),
    ],
)
async def test_the_one_real_root_is_never_a_complex_set(text: str, answer: str) -> None:
    verified = await _verified(text)
    assert verified is not None and verified.display_answer == answer


async def test_a_named_newton_start_still_iterates() -> None:
    verified = await _verified("Find the root of x^3 - 2x - 5 = 0 near x = 2")
    assert verified is not None and verified.newton_input is not None
    assert verified.display_answer is not None and r"\approx" in verified.display_answer


@pytest.mark.parametrize(
    ("expr", "root", "exact"),
    [
        ("x**2 - 5*x + 6", 2.0, "2"),
        ("x**2 - 2", 1.41421356, None),
        # Newton stops just short of an exact root (review of #2817).
        ("x**3 + x", 3.317e-07, "0"),
        ("7*x - 1", 0.142857142857, "1/7"),
    ],
)
def test_newton_writes_approx_only_on_an_approximation(
    expr: str, root: float, exact: str | None
) -> None:
    found = _exact_root(NewtonMethodInput(expr=expr, variable="x", initial_guess=1.0), root)
    assert (None if found is None else str(found)) == exact


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("find the root of x^3 + x = 0", "x = 0"),
        ("find the root of 7x - 1 = 0", r"x = \frac{1}{7}"),
    ],
)
async def test_an_exact_root_newton_stops_short_of_is_written_exactly(
    text: str, answer: str
) -> None:
    verified = await _verified(text)
    assert verified is not None and verified.display_answer == answer


@pytest.mark.parametrize(
    ("text", "asks"),
    [
        ("Solve 2x+1=7. What is x squared?", True),
        ("If 2x+1=7, what is x^2?", True),
        ("2x+1=7. x^2 = ?", True),
        ("Solve x^2-5x+6=0. Which root is larger?", True),
        ("Find x if 2x + 1 = 7", False),
        ("What is x? 2x+1=7", False),
        ("find the value of x in 3x + 2 = 11", False),
        ("Solve x + y = 5 and x - y = 1. Find x and y.", False),
        ("Find the roots of x^2 - 5x + 6 = 0", False),
        ("hey can you solve 2x+1=7 step by step pls", False),
        ("solve for x: 4(x-2) = 12", False),
    ],
)
def test_more_asked_of_the_unknown_than_its_value(text: str, asks: bool) -> None:
    assert asks_more_than_the_unknowns(text, {"x", "y"}) is asks


def test_a_question_about_the_unknown_is_one_problem_with_its_equation() -> None:
    assert not plan_turn("Solve 2x+1=7. What is x squared?").multi
    # Review of #2816: an "Also," cut, and a solve written with no "=".
    assert not plan_turn("Solve 2x+1=7. Also, what is x squared?").multi
    assert not plan_turn("Solve 2x+1=7. Also find x squared.").multi
    assert not plan_turn("Find the roots of x^2 - 5x + 6. Which root is larger?").multi
    assert not plan_turn("Solve x^2-5x+6=0. Which root is larger?").multi
    assert plan_turn("Solve 3x = 12. Also, what's the capital of France?").multi


async def test_the_correction_line_names_no_internal_check() -> None:
    assert correction_line("x = 6") == "The correct answer is $x = 6$."
    verified = await _verified("solve 2x + 5 = 17")
    out = validate_math_fences("So $x = 7$.\n\n**Answer**\n\n$x = 7$", verified=verified)
    assert "verified answer" not in out
    assert f"```answer\n{VERIFIED_ANSWER_MARKER}\nx = 6\n```" in out


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # Review of #2779 (Claude): a plain ask for the solution keeps its card.
        ("Solve 2x+1=7. What does x equal?", "x = 3"),
        ("Solve 2x+1=7. Box your final answer.", "x = 3"),
        ("Solve 2x+1=7. My answer is 3, is that right?", "x = 3"),
        ("Solve x^2-5x+6=0. What are the two values of x?", r"x = 2 \text{ or } x = 3"),
        ("Solve 2x+1=7. Give x to 2 decimal places", "x = 3"),
        ("what's x if 2x+1=7", "x = 3"),
        # A radical's "square root of" is no equation's root: x = 25, never Newton's 5.
        ("find x if the square root of x = 5", "x = 25"),
    ],
)
async def test_a_plain_ask_for_the_solution_keeps_its_card(text: str, answer: str) -> None:
    verified = await _verified(text)
    assert verified is not None
    assert answer in (verified.display_answer, verified.canonical_answer)


@pytest.mark.parametrize(
    "text",
    [
        "Solve 2x+1=7 and find x squared",
        "Solve 2x+1=7 and find the square of x",
        "Solve 2x+1=7. Now square it.",
        # "The root" of a degree past the count, or a double root Newton only nears.
        "find the root of x^400 - 2 = 0",
        "find the root of x^2-4x+4=0",
    ],
)
async def test_an_and_clause_or_a_pronoun_asks_more(text: str) -> None:
    verified = await _verified(text)
    assert verified is None or not (verified.display_answer or verified.canonical_answer)


@pytest.mark.parametrize(
    "text",
    [
        "Solve 2x+1=7. What is the answer to 12*4?",
        "Solve 2x+1=7. What does the x in x-ray stand for?",
    ],
)
def test_another_question_stays_its_own_request(text: str) -> None:
    assert plan_turn(text).multi


@pytest.mark.parametrize(
    "text",
    [
        # Review of #2779 (Claude, third pass): a radical is no Newton problem, a named
        # method picks no root of several, and an "and" ask or a negation asks more.
        "find x if the sq root of x = 5",
        "find x if the 3rd root of x = 2",
        "find x if the square-root of x = 5",
        "find x if the cubic root of x = 2",
        "Use Newton's method to find the larger root of x^2 - 5x + 6 = 0",
        "find the larger root of x^2-5x+6=0 starting at 1",
        "Solve 2x+1=7 and square the answer",
        "Solve 2x+1=7 and double it",
        "Solve 2x+1=7. What is -x?",
    ],
)
async def test_no_wrong_card_after_the_third_review(text: str) -> None:
    verified = await _verified(text)
    assert verified is None or not (verified.display_answer or verified.canonical_answer)
    assert verified is None or verified.newton_input is None


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("find the root of e^x = 3", r"x = \ln 3"),
        ("Solve 2x + 3 = 11 for x (3 marks)", "x = 4"),
        ("Find (x, y) if x + y = 5 and x - y = 1", "x = 3, y = 2"),
        ("Solve for x by first isolating x: 2x+1=7", "x = 3"),
        ("Solve x^2-5x+6=0. Write the roots from smallest to largest.", r"x = 2 \text{ or } x = 3"),
        ("Solve 2x+1=7. Give x in lowest terms", "x = 3"),
        ("Solve 2x+1=7. Find x using inverse operations.", "x = 3"),
    ],
)
async def test_an_aside_an_adverb_or_a_method_keeps_the_card(text: str, answer: str) -> None:
    verified = await _verified(text)
    assert verified is not None
    assert answer in (verified.display_answer, verified.canonical_answer)


@pytest.mark.parametrize(
    "text",
    [
        # Review of #2779 (Claude, fourth pass).
        "one root of the equation x^2 - 7x + c = 0 is 3. find c",
        "If one root of x^2 - kx + 6 = 0 is 2, find k",
        "solve x^2 - 5x + 6 = 0 numerically",
        "use newton's method to solve x^2 - 9 = 0",
        "find the root of (x+1)^3000 = 2",
    ],
)
async def test_a_parameter_or_one_of_several_roots_gets_no_card(text: str) -> None:
    verified = await _verified(text)
    assert verified is None or not (verified.display_answer or verified.canonical_answer)


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("Solve 2x+1=7, answer = ?", "x = 3"),
        ("Find the roots of x^{2}-5x+6", r"x = 2 \text{ or } x = 3"),
        ("Solve 5x + 3 = 2x + 12 by subtracting 2x from both sides", "x = 3"),
    ],
)
async def test_a_lone_ask_braces_or_a_method_keep_the_card(text: str, answer: str) -> None:
    verified = await _verified(text)
    assert verified is not None
    assert answer in (verified.display_answer, verified.canonical_answer)


def test_a_lone_equals_sign_is_no_crash() -> None:
    assert not asks_more_than_the_unknowns("Solve x^2-5x+6=0. Roots = ?", {"x"})


@pytest.mark.parametrize(
    "text",
    [
        # Review of #2779 (Claude, fifth pass): a named method with no start, on several
        # roots, finds one of them; any ordinal or spelling of a radical is no Newton's.
        "Use Newton's method to find the root of x^2 - 5x + 6 = 0",
        "Find the root of x^2 - 5x + 6 = 0 numerically",
        "use newton's method for x^2 - 9 = 0",
        "solve x^2 - 5x + 6 = 0 numerically",
        "use newton's method to solve x^2 - 9 = 0",
        "find x if the twelfth root of x = 2",
        "find x if the eleventh root of x = 2",
        "find x if the hundredth root of x = 2",
        "find x if the nth root of x = 2",
        "find x if the squre root of x = 5",
        # A count not known with a method named: no check (the coordinator's rule).
        "solve cos(x) = x numerically",
        # Past the degree cap, one real root: the cap alone declines it.
        "find the root of x^21 - 2 = 0",
    ],
)
async def test_newton_checks_only_one_real_root(text: str) -> None:
    verified = await _verified(text)
    assert verified is None or not (
        verified.display_answer or verified.canonical_answer or verified.newton_input
    )


@pytest.mark.parametrize(
    "text",
    [
        "use Newton's method to solve x^2 - 5 = 0 starting at 3",
        "find the root of x^3 - 2x - 5 = 0",
        "use newton's method on x^3 + x - 1 = 0",
    ],
)
async def test_a_written_start_or_one_real_root_still_runs_newton(text: str) -> None:
    verified = await _verified(text)
    assert verified is not None and verified.newton_input is not None


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("Solve 3x+4=10. Why do I divide 3x by 3?", "x = 2"),
        ("Solve 7x - 3 = 4x + 9. Move 4x to the left.", "x = 4"),
        ("Solve 5x + 3 = 2x + 12 by first subtracting 3 then dividing 3x by 3", "x = 3"),
    ],
)
async def test_the_students_own_working_keeps_the_card(text: str, answer: str) -> None:
    verified = await _verified(text)
    assert verified is not None
    assert answer in (verified.display_answer, verified.canonical_answer)


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # Review of #2816, round 2: "it" here is the equation; an order of both roots.
        ("Solve x^2 - 9 = 0. Is it a difference of squares?", r"x = \pm 3"),
        ("Solve x^2 - 4x + 4 = 0. Is it a perfect square?", "x = 2"),
        ("Solve x^2-5x+6=0. Factor it into a product of two brackets.", r"x = 2 \text{ or } x = 3"),
        ("Solve x^2 + 2x - 8 = 0. Write the smaller root first.", r"x = -4 \text{ or } x = 2"),
        ("Solve 3x+4=10. Why do I divide 3x by 3?", "x = 2"),
    ],
)
async def test_a_question_of_the_equation_keeps_the_card(text: str, answer: str) -> None:
    verified = await _verified(text)
    assert verified is not None
    assert answer in (verified.display_answer, verified.canonical_answer)


@pytest.mark.parametrize(
    "text",
    [
        # Review of #2816, round 2: an operation's verb takes the answer.
        "Solve 2x = 10. Add 3 to the answer.",
        "Solve 2x = 10 then add 3 to the answer",
        "Solve 2x = 10. Multiply the answer by 4.",
        "Solve 2a + 3 = 9. What is a squared?",
    ],
)
async def test_an_operation_on_the_answer_gets_no_card(text: str) -> None:
    verified = await _verified(text)
    assert verified is None or not (verified.display_answer or verified.canonical_answer)


def test_a_letter_written_as_a_term_is_an_unknown_for_the_plan() -> None:
    assert not plan_turn("Solve 2a + 3 = 9. What is a squared?").multi


@pytest.mark.parametrize(
    "text",
    [
        # Review of #2817, round 2: a root picked by sign or by a digit ordinal is a pick.
        "find the negative root of x^2 - 4 = 0 starting at 1",
        "find the positive root of x^2 + x - 6 = 0 starting at -5",
        "find the 1st root of x^2-5x+6=0",
        "find the 2nd root of x^2-5x+6=0",
    ],
)
async def test_a_root_picked_by_sign_or_ordinal_gets_no_card(text: str) -> None:
    verified = await _verified(text)
    assert verified is None or not (
        verified.display_answer or verified.canonical_answer or verified.newton_input
    )


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # Review of #2817, round 2: an exact root keeps the server-written reply.
        ("Use Newton method to solve x^2-0.25=0 starting at 1", r"x = \frac{1}{2}"),
        ("Use Newton method to solve x^2-2=0 starting at 1", r"x \approx 1.41421"),
    ],
)
async def test_a_direct_newton_reply_writes_the_root_as_its_card_does(
    text: str, answer: str
) -> None:
    from app.modules.math.tools.direct import (
        can_direct_verified_math_reply,
        format_direct_math_reply,
    )

    verified = await _verified(text)
    assert verified is not None and can_direct_verified_math_reply(verified, text)
    assert f"${answer}$" in format_direct_math_reply(verified, text)


@pytest.mark.parametrize(
    "text",
    [
        # The card is the root only when the whole ask is the root (follow-up to #2817).
        "find the root of x^3 - 2x - 5 = 0 and square it",
        "find the root of x^3 - 2x - 5 = 0. What is x squared?",
        "find the root of x^3 - 2x - 5 = 0 then add 3 to it",
        "use newton's method on x^3 + x - 1 = 0 starting at 1, then double the answer",
        # A repeated root, even from a written start: Newton only nears it.
        "find the root of x^3 = 0 starting at 1",
        "Use Newton method to solve x^2-4x+4=0 starting at 1",
        # (x - 1)^2 (2x + 1): any repeated root declines the run, even one whose start
        # reaches the simple root -1/2 (the rule, not the start, decides).
        "Use Newton method to solve 2x^3-3x^2+1=0 starting at -1",
    ],
)
async def test_newton_answers_only_the_root_and_never_nears_a_repeated_one(text: str) -> None:
    verified = await _verified(text)
    assert verified is None or not (
        verified.display_answer or verified.canonical_answer or verified.newton_input
    )


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("Find the root of x^3 - 2x - 5 = 0 between 2 and 3", r"x \approx 2.09455"),
        ("use Newton's method to solve x^2 - 5 = 0 starting at 3", r"x \approx 2.23607"),
        ("Use Newton method to solve x^2-0.25=0 starting at 1", r"x = \frac{1}{2}"),
    ],
)
async def test_a_simple_root_asked_alone_keeps_its_card(text: str, answer: str) -> None:
    verified = await _verified(text)
    assert verified is not None and verified.display_answer == answer
