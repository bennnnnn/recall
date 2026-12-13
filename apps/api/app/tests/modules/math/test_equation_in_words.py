"""One equation among a few words with no number of their own is that equation to solve: a
follow-up's new equation ("what about if it was 2x+3=12") read as no maths, and its answer
came unchecked, in another layout, as "x = 4.50" (QA chat, 2026-12-12)."""

from __future__ import annotations

import pytest

from app.modules.math.tools.extract import extract_math_intent


@pytest.mark.parametrize(
    "text",
    [
        "what about if it was 2x+3=12",
        "and if it was 2x+3=12?",
        "now try 2x + 3 = 12",
        "2x+3=12 instead",
        "how about x/4+1=3",
        "y si fuera 2x+3=12",
    ],
)
def test_one_equation_in_a_few_words_is_solved(text: str) -> None:
    intent = extract_math_intent(text)
    assert intent is not None and intent.operation == "solve" and intent.kind == "equation"


@pytest.mark.parametrize(
    "text",
    [
        # An answer, not a problem.
        "the answer was x=4 right?",
        # A check: a number in the words around it.
        "is 2x+3=12 true when x is 4",
        # A value changed in words is the chat's.
        "what if the 11 was a 12",
        # A restriction with no verb, held to the readers' check; a power picks among roots
        # (review of #3039).
        "x^2 = 4 in N",
        "x^2 = 9 positive",
        "x^2=9 for natural numbers",
        "x^2-5x+6=0 smallest solution",
        "x^2 = 9 with x natural",
        "what about x^2=9",
        "2x+3=12 in N",
        # A sign outside the run belongs to the equation; a power in brackets is no linear
        # equation (review of #3039).
        "what about √x+1=3",
        "what about \u20132x+3=12",
        "try ±x+1=3",
        "what about 2x+3=12%",
        "what about (x-2)^2=9",
        "what about (x+1)(x-1)=8",
        # A formula quoted, nothing to solve.
        "my teacher wrote v=d/t on the board",
        "the slope formula m=(y2-y1)/(x2-x1)",
    ],
)
def test_what_is_no_lone_equation_is_read_as_none(text: str) -> None:
    assert extract_math_intent(text) is None


@pytest.mark.wall_clock
def test_a_long_text_is_never_read_as_a_follow_up() -> None:
    """A pasted 32,000-character sequence took 19 s in the run's pattern (review of #3039)."""
    import time

    started = time.monotonic()
    assert extract_math_intent("ACGT" * 8000) is None
    assert time.monotonic() - started < 2
