"""A 0/0 limit shows its working, however many rounds of L'Hôpital's rule it takes.

2026-11-06: "the limit of (1-cos x)/x^2 as x goes to 0" was a bare ``1/2`` card: one
round gives ``sin x / 2x``, still 0/0, and the working stopped there.
"""

from __future__ import annotations

import pytest
from sympy import Symbol, cos, exp, sin

from app.core.config import Settings
from app.modules.math.match.calculus import limit_side_in_words, parse_limit
from app.modules.math.schemas import MathIntent, is_declined
from app.modules.math.tools import _build_verified_block, extract_math_intent
from app.modules.math.tools.block.limits import _lhopital_rows
from app.modules.math.tools.prompt import _model_intent_is_users
from app.services.subjects.dispatch import build_subject_augmentation, maybe_direct_subject_reply


async def _reply(text: str) -> tuple[str | None, str | None]:
    settings = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)
    augmentation = await build_subject_augmentation(text, settings)
    verified = augmentation.verified
    answer = getattr(verified, "canonical_answer", None) if verified is not None else None
    return answer, maybe_direct_subject_reply(verified, text)


x = Symbol("x", real=True)


@pytest.mark.parametrize(
    ("top", "bottom", "value", "rounds"),
    [
        (sin(x), x, 1, 1),
        (1 - cos(x), x**2, 0.5, 2),
        (exp(x) - 1 - x, x**2, 0.5, 2),
        (x - sin(x), x**3, 1 / 6, 3),
    ],
)
def test_lhopital_rows_take_as_many_rounds_as_the_limit_needs(
    top: object, bottom: object, value: float, rounds: int
) -> None:
    from sympy import nsimplify

    rows = _lhopital_rows(top, bottom, x, 0, nsimplify(value))
    assert rows is not None
    assert len(rows) == rounds


def test_a_wrong_value_is_never_worked_towards() -> None:
    assert _lhopital_rows(1 - cos(x), x**2, x, 0, 1) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "answer", "lines"),
    [
        (
            "what is the limit of (1-cos x)/x^2 as x goes to 0",
            r"\frac{1}{2}",
            [
                r"\lim_{x \to 0} \frac{\sin{\left(x \right)}}{2 x}",
                r"$= \lim_{x \to 0} \frac{\cos{\left(x \right)}}{2}$ — $\frac{0}{0}$ again",
                r"$= \frac{1}{2}$ — substitute $x = 0$",
            ],
        ),
        (
            "lim x->0 (x - sin x)/x^3",
            r"\frac{1}{6}",
            [r"\lim_{x \to 0} \frac{\cos{\left(x \right)}}{6}", "L'Hôpital's rule"],
        ),
        (
            "limit as x approaches 2 of (x^2-4)/(x-2)",
            "4",
            ["factor and cancel", r"\lim_{x \to 2} \left(x + 2\right) = 4"],
        ),
    ],
)
async def test_the_limit_reply_shows_each_step(text: str, answer: str, lines: list[str]) -> None:
    got, reply = await _reply(text)
    assert got == answer
    assert reply is not None
    for line in lines:
        assert line in reply


@pytest.mark.asyncio
async def test_a_limit_with_another_request_keeps_the_model() -> None:
    _, reply = await _reply("limit as x approaches 2 of (x^2-4)/(x-2) and tell me a joke")
    assert reply is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("limit of 1/x - 1/sin(x) as x approaches 0", "0"),
        ("limit of (1/x - 1/(exp(x)-1)) as x approaches 0", r"\frac{1}{2}"),
    ],
)
async def test_infinity_minus_infinity_is_not_worked_as_zero_over_zero(
    text: str, answer: str
) -> None:
    got, reply = await _reply(text)
    assert got == answer
    # No working of its own, so no server reply: the model writes the method around the
    # checked card (main's rule since #2311), and the server never works it as 0/0.
    assert reply is None


def test_a_failing_limit_loses_the_working_not_the_turn() -> None:
    from unittest.mock import patch

    with patch("sympy.limit", side_effect=NotImplementedError("no limit")):
        assert _lhopital_rows(sin(x), x, x, 0, 1) is None


@pytest.mark.parametrize(
    ("typed", "point", "direction"),
    [
        (r"$\lim_{x\to {0}^{+}}\frac{1}{x}$", "0", "+"),
        (r"$\lim_{x\to {-2}^{-}}\frac{1}{x}$", "-2", "-"),
        (r"$\lim_{x\to 0^{+}}\frac{1}{x}$", "0", "+"),
    ],
)
def test_a_one_sided_limit_reads_as_the_keypad_writes_it(typed, point, direction):
    hit = parse_limit(typed)
    assert hit is not None
    assert (hit.point, hit.direction, hit.expr.rstrip("$")) == (point, direction, r"\frac{1}{x}")


@pytest.mark.parametrize(
    ("typed", "answer"),
    [
        (r"$\lim_{x\to {\frac{\pi }{2}}^{-}}\tan(x)$", r"\infty"),
        (r"$\lim_{x\to {\frac{\pi }{2}}^{+}}\tan(x)$", r"-\infty"),
        (r"$\lim_{x\to \frac{\pi}{2}^{-}}\tan(x)$", r"\infty"),
        (r"$\lim_{x\to \frac{\pi}{2}}\sin(x)$", "1"),
        (r"$\lim_{x\to {2\pi }^{-}}\cos(x)$", "1"),
        (r"$\lim_{x\to {e}^{-}}\ln(x)$", "1"),
        (r"$\lim_{x\to {2e}^{+}}\frac{x}{e}$", "2"),
        (r"$\lim_{x\to {\frac{1}{2}}^{+}}\frac{1}{x}$", "2"),
        (r"$\lim_{x\to -\frac{1}{2}}\frac{1}{x}$", "-2"),
        (r"$\lim_{x\to {-2}^{-}}\frac{1}{x}$", r"- \frac{1}{2}"),
        (r"$\lim_{x\to {0}^{+}}\frac{1}{x}$", r"\infty"),
    ],
)
def test_a_limit_at_any_number_is_read_whole(typed: str, answer: str) -> None:
    intent = extract_math_intent(typed)
    assert intent is not None and intent.kind == "limit"
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and block.canonical_answer == answer


@pytest.mark.parametrize(
    "typed", [r"$\lim_{x\to {a}^{-}}x$", r"$\lim_{x\to {\frac{\pi }{2}}^{-}}$"]
)
def test_a_point_with_a_letter_or_no_expression_is_not_read(typed: str) -> None:
    intent = extract_math_intent(typed)
    assert intent is None or intent.kind != "limit"


def test_a_model_reading_that_lost_the_side_is_not_the_users() -> None:
    lost = MathIntent(kind="limit", expr="tan(x)", variable="x", limit_point="pi/2")
    assert not _model_intent_is_users(r"$\lim_{x\to {\frac{\pi }{2}}^{-}}\tan(x)$", lost)
    for asked in (
        "limit of tan(x) as x goes to pi/2 from the left",
        "Find the left-hand limit of tan(x) as x approaches pi/2",
        "Find the right hand limit of tan(x) as x approaches pi/2",
        "Find the one-sided limit of tan(x) as x approaches pi/2",
    ):
        assert not _model_intent_is_users(asked, lost)


@pytest.mark.parametrize(
    ("typed", "answer"),
    [
        (r"$\int_{0}^{1}x\,dt$", "x"),
        (r"$\int_{0}^{1}t\,dt$", r"\frac{1}{2}"),
        (r"$\int_{0}^{1}x\,dy$", "x"),
        (r"$\int_{0}^{1}x y\,dy$", r"\frac{x}{2}"),
        (r"$\int_{0}^{\pi}\sin(x)\,dx$", "2"),
        (r"$\int_{0}^{2}3\,dt$", "6"),
    ],
)
def test_a_bounded_integral_keeps_its_differential(typed: str, answer: str) -> None:
    intent = extract_math_intent(typed)
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and block.canonical_answer == answer


@pytest.mark.parametrize(
    ("typed", "answer"),
    [
        (r"Find the left-hand limit: $\lim_{x\to \frac{\pi}{2}}\tan(x)$", r"\infty"),
        (r"Find the right hand limit of $\lim_{x\to \pi}\frac{1}{x-\pi}$", r"\infty"),
        (r"Find the left-hand limit: $\lim_{x\to 0}\frac{1}{x}$", r"-\infty"),
        ("left limit: lim x->0 1/x", r"-\infty"),
    ],
)
def test_a_side_named_in_words_is_the_side_worked(typed: str, answer: str) -> None:
    intent = extract_math_intent(typed)
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and block.canonical_answer == answer


@pytest.mark.parametrize(
    "typed",
    [
        r"Find the one-sided limits of $\lim_{x\to 0}\frac{1}{x}$",
        r"Find the left- and right-hand limits: $\lim_{x\to 0}\frac{1}{x}$",
        r"Find the limits from the left and right: $\lim_{x\to 0}\frac{1}{x}$",
        r"Find the limits from the right and the left: $\lim_{x\to 0}\frac{1}{x}$",
        r"Find the limits from the left and from the right: $\lim_{x\to 0}\frac{1}{x}$",
        r"Find the limits from above and below: $\lim_{x\to 0}\frac{1}{x}$",
        r"Find the limit from the left, then from the right: $\lim_{x\to 0}\frac{|x|}{x}$",
        r"Find the limit from the right and then from the left: $\lim_{x\to 0}\frac{|x|}{x}$",
        r"Find the left limit and the right limit: $\lim_{x\to 0}\frac{|x|}{x}$",
        r"Find the left/right limits: $\lim_{x\to 0}\frac{1}{x}$",
        r"Compare the left and right limits: $\lim_{x\to 0}\frac{1}{x}$",
        r"Find the left-hand and right-hand limits: $\lim_{x\to \pi}\frac{1}{x-\pi}$",
    ],
)
def test_both_sides_named_get_no_single_answer(typed: str) -> None:
    assert is_declined(extract_math_intent(typed))


@pytest.mark.parametrize(
    ("words", "side"),
    [
        ("Find the left-hand limit of 1/x", "-"),
        ("the right sided limit", "+"),
        ("the left limit", "-"),
        ("the limit from the right", "+"),
        ("as x approaches 0 from the left", "-"),
        ("as x approaches a from below", "-"),
        ("as x approaches pi, from above", "+"),
        ("Did I get the right limit?", None),
        ("Using the function from above, find the limit", None),
        ("the one-sided limits", None),
        ("Expand the right-hand side, then find the limit", "+-"),
        ("Is this the right answer for the limit?", "+-"),
        ("What is the limit? I have two minutes left", "+-"),
    ],
)
def test_a_side_is_taken_only_from_words_that_mean_one(words: str, side: str | None) -> None:
    assert limit_side_in_words(words) == side


@pytest.mark.parametrize(
    "typed",
    [
        r"Did I get the right limit? $\lim_{x\to 0}\frac{1}{x}$",
        r"Using the function from above, find $\lim_{x\to 0}\frac{|x|}{x}$",
    ],
)
def test_words_that_may_mean_no_side_never_give_one(typed: str) -> None:
    intent = extract_math_intent(typed)
    assert intent is None or is_declined(intent)


def test_a_limit_that_names_no_side_is_two_sided() -> None:
    intent = extract_math_intent(r"Find $\lim_{x\to 0}\frac{1}{x}$")
    assert intent is not None and intent.limit_direction == "+-"
