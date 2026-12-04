"""A trig equation's interval said in words is read, or the server stamps no general solution.

"tan x = 3 solve it between 0 and 360 pls" (stem-math-b#46, 2026-12-03) got a checked
"x = πk + arctan 3, k an integer" under working that found 71.565° and 251.565°: the guard that
keeps an interval from being dropped read only "tan(x)", never "tan x", and "between 0 and
360" was no interval any reader took.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.core.config import Settings
from app.modules.math.tools.extract import trig_domain_would_be_dropped
from app.services.subjects.dispatch import build_subject_augmentation

_SETTINGS = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)


async def _answer(text: str) -> str | None:
    verified: Any = (await build_subject_augmentation(text, _SETTINGS)).verified
    if verified is None:
        return None
    return verified.display_answer or verified.canonical_answer


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("tan x = 3 solve it between 0 and 360 pls", r"x \approx 71.57^\circ,\;251.57^\circ"),
        ("solve 2 sin x = 1 from 0 to 360", r"x = 30^\circ,\;150^\circ"),
        ("solve cos x = -0.5 between 0° and 360°", r"x = 120^\circ,\;240^\circ"),
        ("solve sin(x) = 0.5 between 0 and 2pi", r"x = \frac{\pi}{6},\;\frac{5 \pi}{6}"),
        # Declined while no reader took an interval in words (test_math_trig_domains).
        ("Solve sin(x)=1/2 between 0 and pi", r"x = \frac{\pi}{6},\;\frac{5 \pi}{6}"),
        ("Solve sin(x)=1/2 from 0 to pi", r"x = \frac{\pi}{6},\;\frac{5 \pi}{6}"),
        (
            "Solve sin(x)=1/2 between -2*pi and 2*pi",
            r"x = - \frac{11 \pi}{6},\;- \frac{7 \pi}{6},\;\frac{\pi}{6},\;\frac{5 \pi}{6}",
        ),
    ],
)
async def test_an_interval_in_words_is_read(text: str, answer: str) -> None:
    assert await _answer(text) == answer


async def test_a_solution_at_an_end_of_an_interval_in_words_is_not_guessed() -> None:
    # 0° and 360° solve sin x = 0; "between" does not say whether the ends are in.
    assert await _answer("solve sin x = 0 between 0 and 360") is None


async def test_with_no_interval_the_general_solution_stands() -> None:
    assert await _answer("solve tan x = 3") == (
        r"x = \pi k + \arctan{\left(3 \right)},\quad k \in \mathbb{Z}"
    )


@pytest.mark.parametrize(
    ("expression", "text", "dropped"),
    [
        ("tan x 3", "tan x = 3 for x in [0, 2pi)", True),
        ("tan(x) 3", "tan(x) = 3 between 0 and 360", True),
        (r"\sin x 0.5", r"\sin x = 0.5 between 0 and 360", True),
        ("tan x 3", "solve tan x = 3", False),
        ("x 3", "x = 3 between 0 and 360", False),
        # A word that only starts with a trig name is none (review of #2784).
        ("cost 20+5*x", "cost = 20 + 5x between 0 and 360", False),
        ("total_cost 20+5*x", "total_cost = 20 + 5x between 0 and 360", False),
    ],
)
def test_a_bare_trig_argument_keeps_its_interval_guard(
    expression: str, text: str, dropped: bool
) -> None:
    assert trig_domain_would_be_dropped(expression, text) is dropped


@pytest.mark.parametrize(
    "text",
    [
        # Below 90 with no pi: degrees or radians, the words do not say (review of #2784).
        "solve sin x = 0.5 between 0 and 45",
        "solve sin x = 0.5 between 0 and 60",
        "solve sin x = 0.5 between 0 and 89",
        # An interval no reader takes, or a word that bounds: never the general solution.
        "solve tan x = 3 for 0 to 2pi",
        "solve tan x = 3 from 0 through 360",
        "solve tan x = 3, 0 to 360",
        "solve tan x = 3 from 0 up to 360",
        "solve tan x = 3 from zero to 360",
        "solve tan x = 3 between 0 & 360",
        "solve tan x = 3 btw 0 and 360",
        "solve tan x = 3 for acute x",
        "solve tan x = 3 over one full turn",
        "solve sin x = 0.5 strictly between 0 and 360",
    ],
)
async def test_an_interval_not_read_stamps_no_card(text: str) -> None:
    assert await _answer(text) is None


async def test_bounds_said_in_radians_are_radians() -> None:
    answer = await _answer("solve sin x = 0.5 between 0 and 6.28")
    assert answer == r"x = \frac{\pi}{6},\;\frac{5 \pi}{6}"
    said = await _answer("solve sin x = 0.5 between 0 and 360 radians")
    assert said is not None and r"^\circ" not in said


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # The interval clause, whatever word opens it, is no part of the equation: "3 on 0"
        # was the right side and x = 0, pi the card (review of #2784).
        ("2 cos x = 1 on 0 <= x <= 2pi", r"x = \frac{\pi}{3},\;\frac{5 \pi}{3}"),
        ("sin x = 0.5 on 0 <= x <= 2pi", r"x = \frac{\pi}{6},\;\frac{5 \pi}{6}"),
        ("tan x = 1 on 0 <= x < 2pi", r"x = \frac{\pi}{4},\;\frac{5 \pi}{4}"),
        ("For 0 <= x <= 360 degrees, solve sin x = 0.5", r"x = 30^\circ,\;150^\circ"),
        # An order about the answer, a greeting or thanks says nothing of the solutions.
        (
            "tan x = 3 solve it between 0 and 360, show working",
            r"x \approx 71.57^\circ,\;251.57^\circ",
        ),
        ("tan x = 3 solve it between 0 and 360 thanks", r"x \approx 71.57^\circ,\;251.57^\circ"),
        ("hi! tan x = 3 solve it between 0 and 360", r"x \approx 71.57^\circ,\;251.57^\circ"),
        ("solve sin x = 0.5 between 0 and 360 exactly", r"x = 30^\circ,\;150^\circ"),
    ],
)
async def test_the_interval_and_the_ask_around_it_are_read(text: str, answer: str) -> None:
    assert await _answer(text) == answer


async def test_an_interval_after_on_is_not_the_right_side() -> None:
    answer = await _answer("solve tan x = 3 on 0 <= x < 2pi")
    assert answer is not None and r"\arctan" in answer and "x = 0" not in answer


@pytest.mark.parametrize(
    "text",
    [
        # Review of #2784 (Claude): a coefficient against the name, a reversed "from", a
        # degree mark beside a pi bound, an end that is a decimal.
        "solve 2sin(x)=1 from 0 through 360",
        "solve 3tan(x)=3 btw 0 and 360",
        "solve 2sin(x) = 1 for acute x",
        "solve sin x = 0.5 from 360 to 0",
        "solve sin x = 0.5 between 0° and 2pi",
        "solve tan(x - 0.5) = 0 between 0.5 and 3",
    ],
)
async def test_a_bound_the_reader_cannot_be_sure_of_stamps_no_card(text: str) -> None:
    assert await _answer(text) is None


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("solve sin x = 0.5 between 360 and 0", r"x = 30^\circ,\;150^\circ"),
        ("solve sin x = 0.5 between 2pi and 0", r"x = \frac{\pi}{6},\;\frac{5 \pi}{6}"),
        # Not trig at all: "using" holds a "sin", and the algebra reader answers.
        ("solve x + 5 = 150 using subtraction, between 0 and 200", "x = 145"),
        ("solve sinh(x) = 1 over the reals", r"x = \ln{\left(1 + \sqrt{2} \right)}"),
    ],
)
async def test_bounds_in_either_order_and_look_alikes(text: str, answer: str) -> None:
    assert await _answer(text) == answer


@pytest.mark.parametrize("text", ["Solve sin(theta) = 1/2", "solve 2 sin(theta) = 1"])
async def test_a_spelled_out_variable_keeps_the_general_solution(text: str) -> None:
    answer = await _answer(text)
    assert answer is not None and r"2 \pi k" in answer


@pytest.mark.parametrize(
    "text",
    [
        # Review of #2784 (Claude, round 2): a second relation, a constant inside a degree
        # argument, a condition after an answer order.
        "solve cos x = 0.5 between 0 and 360 for x > 180",
        "solve sin x = 0.5 between 0 and 360 and cos x = 0",
        "solve cos(x - 30) = 0.5 between 0 and 360",
        "sin(2x + 60) = 0.5 between 0 and 180",
        "solve tan x = 3 between 0 and 360. Give your answer correct to 1 decimal place where x is acute",
        "solve tan x = 3 between 0 and 360. Round your answer to 1 dp for x > 180",
        "solve tan x = 3 between 0 and 360 to the nearest degree in the third quadrant",
        "Solve sin(x) = 0.5. Give your answers to 1 dp for acute x",
    ],
)
async def test_more_than_the_interval_declines(text: str) -> None:
    assert await _answer(text) is None


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("Between 0 and 360, solve sin x = 0.5", r"x = 30^\circ,\;150^\circ"),
        (
            "solve sin x = 0.5 between 0 and 360. Give your answer to 1 decimal place.",
            r"x = 30^\circ,\;150^\circ",
        ),
    ],
)
async def test_an_interval_first_or_a_bare_answer_order_is_read(text: str, answer: str) -> None:
    assert await _answer(text) == answer


@pytest.mark.parametrize(
    "text",
    [
        "Find the general solution to 2sin x = 1",
        "solve sin(x) = 1/2 over the reals",
        "Solve the trig equation sin x = 1/2",
        "how do I solve sin x = 0.5",
    ],
)
async def test_a_plain_ask_keeps_the_general_solution(text: str) -> None:
    answer = await _answer(text)
    assert answer is not None and r"\pi k" in answer
