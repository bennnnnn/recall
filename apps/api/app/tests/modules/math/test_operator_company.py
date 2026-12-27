"""Maths with something beside its integral, sum, limit or derivative: the chat verifies the
whole of it or nothing, never the operator alone."""

import pytest

from app.core.config import get_settings
from app.modules.math.schemas import is_declined
from app.modules.math.tools.block import verified_block
from app.modules.math.tools.extract import extract_math_intent
from app.modules.math.tools.prompt import build_math_augmentation, read_math_request


def _verified(text: str) -> str | None:
    request = read_math_request(
        text,
        has_image_attachment=False,
        image_math_extract=None,
        needs_math=None,
        prior_user_messages=None,
    )
    assert request.intent is not None, "no model is asked to read the operator alone"
    block = verified_block(request.intent, get_settings())
    return block.canonical_answer if block is not None else None


@pytest.mark.parametrize(
    "text, whole",
    [
        (r"$3+\int_{0}^{1}x\,dx$", r"\frac{7}{2}"),
        ("$3\u2212\\int_{0}^{1}x\\,dx$", r"\frac{5}{2}"),
        (r"Work out $2\sum_{n=1}^{5}n$", "30"),
        (r"$2\lim_{x\to 0}\frac{\sin(x)}{x}$", "2"),
        (r"$\frac{d}{dx}(x^{2})+3$", "2 x + 3"),
        (r"pi \lim_{x\to 1}x", r"\pi"),
        (r"2\lim_{x\to 0}\frac{\sin(x)}{x}", "2"),
    ],
)
def test_all_of_it_is_answered_not_the_operator_alone(text: str, whole: str) -> None:
    assert _verified(text) == whole
    # Declined by the one reader every route to an answer asks, a tool's call included.
    assert is_declined(extract_math_intent(text))


@pytest.mark.parametrize(
    "text, answer",
    [
        (r"$\int_{0}^{1}x\,dx$", r"\frac{1}{2}"),
        (r"$\sum_{n=1}^{5}n$", "15"),
        (r"$\lim_{x\to 0}\frac{\sin(x)}{x}$", "1"),
        (r"$\frac{d}{dx}(x^{2}+3)$", "2 x"),
        (r"$\frac{d}{dx}x^{2}$", "2 x"),
        (r"$\int x^{2}\,dx$", r"\frac{x^{3}}{3} + C"),
        (r"Differentiate $x^2$", "2 x"),
        (r"$\lim_{x\to 4}sqrt(x)$", "2"),
        (r"$2\times 7\frac{1}{3}$", r"\frac{44}{3}"),
        (r"$1\frac{1}{2}\times 2\frac{1}{3}$", r"\frac{7}{2}"),
        (r"$44\frac{2}{2}4$", "176"),
        (r"$\int_{0}^{1}2\frac{1}{3}x\,dx$", r"\frac{7}{6}"),
    ],
)
def test_what_stands_alone_is_still_answered(text: str, answer: str) -> None:
    assert _verified(text) == answer


async def test_the_model_works_to_the_whole_value() -> None:
    note, block = await build_math_augmentation(r"$\frac{d}{dx}(x^{2})+3$", get_settings())
    assert block is not None and block.canonical_answer == "2 x + 3"
    assert not block.allow_direct, "the working is the model's to write"
    assert note is not None and r"\frac{d}{dx}(x^{2})+3 = 2 x + 3" in note


def test_a_second_formula_leaves_the_question_to_the_model() -> None:
    reading = extract_math_intent(r"Is $3+\int_{0}^{1}x\,dx$ the same as $\frac{7}{2}$?")
    assert reading is None or verified_block(reading, get_settings()) is None


@pytest.mark.parametrize(
    "text",
    [
        r"$2\times\int x^{2}\,dx$",
        r"$2\lim_{x\to 0}\frac{\sin(x)}{x}$ + 3",
        r"$2\int x^{2}\,dx$",
        r"What is $3+\int_{0}^{1}x\,dx$ squared?",
        r"What is twice $3+\int_{0}^{1}x\,dx$?",
        r"$\sum_{n=1}^{5}n+2$",
        r"$\int x^{2}\,dx+3$",
        r"$\frac{d^{2}}{dx^{2}}(x^{3})+3$ at x = 2",
    ],
)
def test_what_the_reader_cannot_work_out_whole_gets_no_answer(text: str) -> None:
    """Review of #3266: the integral's own value, or the derivative without its point."""
    reading = extract_math_intent(text)
    assert reading is None or verified_block(reading, get_settings()) is None


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        (r"Find \lim_{x\to 1}x", "1"),
        (r"Compute \sum_{n=1}^{5}n", "15"),
        (r"What is \lim_{x\to 1}x?", "1"),
        (r"Find 2\lim_{x\to 0}\frac{\sin(x)}{x}", "2"),
        (r"Evaluate the limit \lim_{x\to 2}x^{2}", "4"),
    ],
)
def test_the_words_before_a_bare_formula_are_no_letters(text: str, answer: str) -> None:
    """Review of #3266: "Find" before bare LaTeX was multiplied into the answer."""
    reading = extract_math_intent(text)
    block = reading and verified_block(reading, get_settings())
    assert block and block.canonical_answer == answer


def test_a_hard_integral_alone_is_not_worked_out_to_see_it_stands_alone() -> None:
    """Review of #3266: it took 3.9 s of the turn's 3 s for its readings."""
    from unittest.mock import patch

    from app.modules.math.calculator import company

    with patch.object(company, "read_expression", side_effect=AssertionError):
        lone = r"\int_{0}^{1}\frac{e^{x^{2}}}{1+x^{4}}\,dx"
        assert not company.operator_has_company(lone)
