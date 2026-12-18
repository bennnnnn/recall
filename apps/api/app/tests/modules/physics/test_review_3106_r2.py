"""Review of #3106, round 2 (physics): a signed change of height energy for a body that ends
lower, a doubt that stops at "and", and a scene drawn from its result in SI."""

from __future__ import annotations

import pytest

from app.modules.physics.display import plain_quantity
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.solver import solve_physics


def _answer(text: str) -> str | None:
    intent = extract_physics_intent(text)
    if intent is None:
        return None
    quantity = solve_physics(intent).quantities[0]
    return plain_quantity(quantity.value, quantity.unit)


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # Leaving a height and landing below it: the change is negative (a checked +29.43 J).
        (
            "A 2 kg ball rolls off a 1.5 m table. What is the change in its gravitational "
            "potential energy when it hits the floor?",
            "-29.43 J",
        ),
        (
            "A 2 kg ball is thrown horizontally from a 20 m cliff. What is the change in its "
            "gravitational potential energy when it lands?",
            "-392.40 J",
        ),
        (
            "A 2 kg box falls 4 m. What is the change in its gravitational potential energy?",
            "-78.48 J",
        ),
        # A size, or a loss named in words, keeps the positive value.
        (
            "A 2 kg box falls 4 m. What is the magnitude of the change in its gravitational "
            "potential energy?",
            "78.48 J",
        ),
        (
            "A 2 kg ball is thrown horizontally from a 20 m cliff. How much gravitational "
            "potential energy does it lose by the time it hits the ground?",
            "392.40 J",
        ),
        # Up, or a height where it is: positive.
        (
            "A 3 kg box is lifted 2 m. What is the change in its gravitational potential energy?",
            "58.86 J",
        ),
        (
            "A 3 kg box is at a height of 2 m. What is its gravitational potential energy?",
            "58.86 J",
        ),
    ],
)
def test_a_signed_change_of_height_energy_keeps_its_sign(text: str, answer: str) -> None:
    assert _answer(text) == answer


def test_a_body_landing_where_it_left_is_no_drop() -> None:
    # Kicked from the ground: it lands where it left, so 5 m is no fall of mgh's.
    text = (
        "A 2 kg ball is kicked from the ground and reaches a height of 5 m. What is the change "
        "in its gravitational potential energy when it lands?"
    )
    assert _answer(text) != "-98.10 J"


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # "Not" doubts friction; "and" starts the statement that the acceleration is constant.
        (
            "A car starts from rest. Friction is not present and the acceleration is constant "
            "at 2 m/s² for 3 s. How far does it travel?",
            "9 m",
        ),
        # A height is a size, whichever way is positive.
        (
            "A ball is dropped from 80 m. Take down as positive. What is its height after 2 s?",
            "60.38 m",
        ),
    ],
)
def test_a_settled_question_keeps_its_answer(text: str, answer: str) -> None:
    assert _answer(text) == answer


@pytest.mark.parametrize(
    ("text", "alt"),
    [
        (
            "A train moves at a steady 90 km/h. How long does it take to cover 45 km? Animate it.",
            "takes 1800 s to cover 45000 m",
        ),
        (
            "A car moves at a steady 72 km/h for 2 h. How far does it go? Animate it.",
            "covers 144000 m in 7200 s",
        ),
    ],
)
def test_a_scene_runs_on_its_result_in_si(text: str, alt: str) -> None:
    intent = extract_physics_intent(text)
    assert intent is not None and intent.shown
    scenes = solve_physics(intent).simulation_specs
    assert scenes and alt in (scenes[0].alt or "")
