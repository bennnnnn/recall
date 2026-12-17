# ruff: noqa: RUF003 -- questions write × and −.
"""Verified answers the QA round of 2026-12-17 found wrong, by class: a stated sign convention
the reading did not keep, a change of height energy for a body that never rose or fell by the
stated height, and a constant-acceleration law where the question doubts the constant
acceleration. Each now declines (the model answers, unchecked), and each look-alike the
solver had right still answers."""

from __future__ import annotations

import time

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent

_SETTINGS = Settings(math_tools_enabled=True)


def _answer(text: str) -> str | None:
    intent = extract_physics_intent(text)
    if intent is None:
        return None
    block = build_verified_physics_block(intent, _SETTINGS)
    return None if block is None else block.canonical_answer


@pytest.mark.parametrize(
    "text",
    [
        # Turn 57: 12 kg·m/s for -12.
        "A 3 kg box moves at 4 m/s to the west. With east positive, what is its momentum?",
        "A 3 kg box moves west at 4 m/s. Take east as positive. What is its momentum?",
        # Turn 14: +7 m for -7.
        "From an upper floor a ball is thrown downward at 2 m/s. Take up positive and "
        "g = 10 m/s². How far vertically has its position changed after 1 s, with sign?",
        # A law up positive under "down positive": -9.81 m/s for +9.81.
        "A ball is dropped from 20 m. Take down as positive. What is its velocity after 1 s?",
        "A ball is thrown upward at 20 m/s. Take down as positive and g = 10 m/s². "
        "What is its velocity after 1 s?",
        # A braking car moving west, east positive: the acceleration is +5 m/s².
        "A car moving west at 20 m/s brakes to a stop in 4 s. Take east as positive. "
        "What is its acceleration?",
    ],
)
def test_unread_in_reading_a_stated_positive_direction_declines(text: str) -> None:
    assert _answer(text) is None


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        (
            "A 3 kg box moves at 4 m/s to the east. With east positive, what is its momentum?",
            "12 kg·m/s",
        ),
        (
            "A ball is thrown upward at 20 m/s. Take up positive and g = 10 m/s². "
            "What is its velocity after 3 s?",
            "-10 m/s",
        ),
        (
            "A ball is thrown downward at 2 m/s. Take up as positive and g = 10 m/s². "
            "What is its velocity after 1 s?",
            "-12 m/s",
        ),
        # A scalar asked under a stated axis keeps its answer.
        (
            "A ball is dropped from 20 m. Taking downward as positive, how long does it take "
            "to reach the ground?",
            "2.02 s",
        ),
        # A size asked under a stated axis: no axis signs a speed.
        (
            "A runner travels 60 m west in 20 s. Taking east as positive, find average speed.",
            "3 m/s",
        ),
        # No axis stated: the size, as before.
        ("A 3 kg box moves at 4 m/s to the west. What is its momentum?", "12 kg·m/s"),
    ],
)
def test_unread_in_reading_a_kept_positive_direction_answers(text: str, answer: str) -> None:
    assert _answer(text) == answer


@pytest.mark.parametrize(
    "text",
    [
        # Turn 19: 147.15 J for 0 J.
        "A 3 kg toolbox is moved horizontally from one side of the lower deck to the other. "
        "The deck is 5 m below the bridge. What is the change in gravitational potential energy?",
        "A 2 kg box is pushed horizontally across the floor 4 m. How much work is done against "
        "gravity?",
        # mgh is positive; a body that falls changes its potential energy by -78.48 J.
        "A 2 kg box falls 4 m. What is the change in its gravitational potential energy?",
    ],
)
def test_refuses_a_height_energy_change_the_height_does_not_give(text: str) -> None:
    assert _answer(text) is None


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        (
            "A 3 kg toolbox is lifted from the lower deck to the bridge, 5 m higher. What is the "
            "change in gravitational potential energy?",
            "147.15 J",
        ),
        # Its potential energy as it stands is the height's, wherever it was carried.
        (
            "A 3 kg toolbox is carried horizontally along a deck 5 m above the water. What is "
            "its gravitational potential energy?",
            "147.15 J",
        ),
        (
            "A 2 kg box falls 4 m. How much gravitational potential energy does it lose?",
            "78.48 J",
        ),
        (
            "A worker lowers a 3 kg bucket 4 m at constant speed. With g = 10 m/s², what work "
            "is done by the rope on the bucket?",
            "-120 J",
        ),
    ],
)
def test_refuses_keeps_a_true_height_change(text: str, answer: str) -> None:
    assert _answer(text) == answer


@pytest.mark.parametrize(
    "text",
    [
        # Turn 45: 13.50 m for "no, not without a uniform acceleration".
        "A cart starts at rest and reaches 9 m/s after 3 s. I don't know whether the "
        "acceleration was constant. Can you determine the distance uniquely?",
        "A cart starts at rest and reaches 9 m/s after 3 s. Its acceleration is not "
        "constant. How far does it travel?",
        "A cart starts at rest and reaches 9 m/s after 3 s with a varying acceleration. "
        "How far does it travel?",
    ],
)
def test_refuses_constant_acceleration_the_question_doubts(text: str) -> None:
    assert _answer(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "A cart starts at rest and accelerates uniformly to 9 m/s in 3 s. How far does it go?",
        "A cart starts at rest and reaches 9 m/s after 3 s. Assuming constant acceleration, "
        "how far does it travel?",
    ],
)
def test_refuses_keeps_a_constant_acceleration_said_or_assumed(text: str) -> None:
    assert _answer(text) == "13.50 m"


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # Gravity's work in the possessive was the lift's: +60 J for -60 J (QA, 2026-12-17).
        (
            "An elevator lifts a 2 kg parcel 3 m at constant speed. With g = 10 m/s², find "
            "gravity's work.",
            "-60 J",
        ),
        (
            "A 2 kg box is lowered 3 m at constant speed. With g = 10 m/s², find the work "
            "gravity does.",
            "60 J",
        ),
        (
            "An elevator lifts a 2 kg parcel 3 m at constant speed. With g = 10 m/s², how "
            "much work does gravity do?",
            "-60 J",
        ),
        # QA turn 63 asked whole: the parcel moving down, gravity's work is positive.
        (
            "An elevator lowers a 2 kg parcel 3 m at constant speed. With g = 10 m/s², find "
            "gravity's work.",
            "60 J",
        ),
        # The lift's own work stays the lift's.
        (
            "An elevator lifts a 2 kg parcel 3 m at constant speed. With g = 10 m/s², what "
            "work does the elevator do?",
            "60 J",
        ),
    ],
)
def test_vertical_work_target_reads_gravitys_own_work(text: str, answer: str) -> None:
    assert _answer(text) == answer


def test_spring_scene_walks_one_oscillation() -> None:
    intent = extract_physics_intent(
        "A spring of stiffness 100 N/m carries a 1 kg mass on a frictionless horizontal table. "
        "Pull it 0.10 m from equilibrium and release it. What is its period?"
    )
    assert intent is not None
    block = build_verified_physics_block(intent, _SETTINGS)
    assert block is not None
    springs = [
        spec
        for spec in (block.canonical_fence, *block.canonical_fences)
        if spec and spec.get("type") == "spring"
    ]
    assert springs
    xs = [point[0] for point in springs[0]["bodies"][0]["path"]]
    # One oscillation from +A: it turns back at -A once, never twice (the phone loops it).
    turns = sum(1 for a, b, c in zip(xs, xs[1:], xs[2:], strict=False) if b < a and b <= c)
    assert turns == 1


_PUSHED = "A 3 kg cart starts from rest. A constant force of 6 N acts for 4 s. "


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # QA turn 265: a told ask was no ask, and the first law that fit (a = F/m) answered.
        (_PUSHED + "Animate the cart speeding up and tell me its final speed.", "8 m/s"),
        (_PUSHED + "Predict its final speed.", "8 m/s"),
        (_PUSHED + "Give me its final speed.", "8 m/s"),
        (_PUSHED + "Tell me its acceleration.", "2 m/s²"),
        # A reason told beside a quantity asked leaves the quantity the ask.
        (_PUSHED + "Find its acceleration and tell me why it is constant.", "2 m/s²"),
        # A telling verb that asks no quantity is a second request, never the ask (review of
        # #3109: each was a checked 2 m/s²).
        (_PUSHED + "What is its final speed? Give me the formula too.", "8 m/s"),
        (_PUSHED + "What is its final speed? Give us your working.", "8 m/s"),
        (_PUSHED + "Find its final speed and give me some tips for exams.", None),
        (_PUSHED + "What is its final speed? Give the answer to 2 significant figures.", "8 m/s"),
        # A reason alone asks no quantity: none is picked for the student.
        ("A 2 kg ball is dropped from 20 m. Tell me why it speeds up.", None),
    ],
)
def test_a_told_ask_is_the_quantity_asked(text: str, answer: str | None) -> None:
    assert _answer(text) == answer


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # A level launch from a height still falls that height (review of #3109).
        (
            "A 2 kg ball is thrown horizontally from a 20 m cliff. How much gravitational "
            "potential energy does it lose by the time it hits the ground?",
            "392.40 J",
        ),
        # A doubt about the velocity is no doubt about the acceleration.
        (
            "A car starts from rest. Its velocity is not constant but its acceleration is "
            "constant, and it reaches 9 m/s after 3 s. How far does it travel?",
            "13.50 m",
        ),
    ],
)
def test_refusals_keep_what_the_question_settles(text: str, answer: str) -> None:
    assert _answer(text) == answer


@pytest.mark.wall_clock
def test_acceleration_doubt_reads_a_digit_run_once() -> None:
    from app.modules.physics.law_refusals import _ACCELERATION_IN_DOUBT

    started = time.perf_counter()
    _ACCELERATION_IN_DOUBT.search("1" * 20_000 + "!")
    assert time.perf_counter() - started < 0.05
