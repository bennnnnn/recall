"""Round 2 of the #3109 review: each reader rethought so its class cannot recur."""

from __future__ import annotations

import pytest

from app.modules.physics.ask import ask_clause, told_second_ask
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.law_refusals import _ACCELERATION_IN_DOUBT
from app.modules.physics.parts import asks_count
from app.modules.physics.solver import solve_physics
from app.services.formal.motion_axis import stated_positive


def _answer(text: str) -> str | None:
    from app.modules.physics.display import plain_quantity

    intent = extract_physics_intent(text)
    if intent is None:
        return None
    quantity = solve_physics(intent).quantities[0]
    return plain_quantity(quantity.value, quantity.unit)


_PUSHED = "A 3 kg cart starts from rest. A constant force of 6 N acts for 4 s. "


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # A told verb after a subject or a modal is no order: the question is the ask.
        (
            "A car accelerates uniformly from rest to 20 m/s in 5 s. How far does it travel? "
            "Hint: the slope of the v-t graph will give the acceleration.",
            "50 m",
        ),
        # An order is the ask when nothing else asks.
        (_PUSHED + "Animate the cart speeding up and tell me its final speed.", "8 m/s"),
        (_PUSHED + "Can you tell me its final speed?", "8 m/s"),
        # A question beats an order naming the same quantity.
        (_PUSHED + "What is its final speed? Give me the final speed to 2 s.f.", "8 m/s"),
    ],
)
def test_a_told_ask_is_an_order_only(text: str, answer: str) -> None:
    assert _answer(text) == answer


def test_an_order_naming_another_quantity_is_a_second_ask() -> None:
    text = (
        "A ball is dropped from 20 m. How long does it take to fall? Give me its final speed too."
    )
    assert told_second_ask(text)
    assert asks_count(text) == 2
    assert "how long" in (ask_clause(text) or "").lower()


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # A stated axis signs only a signed quantity: a time, a height, a distance are the
        # same whatever the axis.
        (
            "Take down as positive. A ball is dropped from 20 m. How long does it take to hit "
            "the ground?",
            "2.02 s",
        ),
        ("Take down as positive. A ball is thrown up at 20 m/s. How high does it rise?", "20.39 m"),
        (
            "Take east as positive. A car moving east at 20 m/s decelerates at 5 m/s². How far "
            "does it travel before stopping?",
            "40 m",
        ),
        # "Unknown but constant" doubts nothing.
        (
            "A cart starts at rest and reaches 9 m/s after 3 s. Its acceleration is unknown but "
            "constant. How far does it travel?",
            "13.50 m",
        ),
        # A rise is upward travel, the height it states a change of height.
        (
            "A 0.5 kg pendulum bob is pulled horizontally aside until it rises 0.2 m. What is "
            "its change in potential energy?",
            "0.98 J",
        ),
        # A question about a sign states no axis.
        (
            "A ball is thrown upward at 20 m/s. What is its velocity after 3 s? Is the velocity "
            "on the way down positive or negative here?",
            "-9.43 m/s",
        ),
    ],
)
def test_round_two_answers_come_back(text: str, answer: str) -> None:
    assert _answer(text) == answer


def test_a_stated_axis_still_signs_a_signed_ask() -> None:
    assert (
        _answer(
            "Take down as positive. A ball is thrown upward at 20 m/s. What is its velocity after "
            "3 s?"
        )
        is None
    )


@pytest.mark.parametrize(
    ("text", "doubted"),
    [
        ("its acceleration is unknown but constant.", False),
        ("its acceleration is not zero but constant.", False),
        ("its acceleration is not constant.", True),
        ("i don't know whether the acceleration was constant.", True),
    ],
)
def test_only_a_denial_doubts_constancy(text: str, doubted: bool) -> None:
    assert (_ACCELERATION_IN_DOUBT.search(text) is not None) is doubted


@pytest.mark.parametrize(
    ("text", "positive"),
    [
        ("Is the velocity on the way down positive or negative here?", set()),
        ("Is it negative or positive going up?", set()),
        ("Take down as positive.", {"down"}),
        ("upward is positive", {"up"}),
        ("with east positive", {"east"}),
        ("+ direction is up", {"up"}),
        ("the positive direction is to the right", {"right"}),
    ],
)
def test_an_axis_is_stated_only_as_a_convention(text: str, positive: set[str]) -> None:
    assert stated_positive(text) == positive


def test_side_by_side_runs_to_the_asked_time() -> None:
    text = (
        "A 1 kg ball and a 3 kg ball are dropped together from 80 m. What is the velocity of "
        "each ball after 2 s?"
    )
    intent = extract_physics_intent(text)
    assert intent is not None
    (scene,) = solve_physics(intent).simulation_specs
    radius = scene.bodies[0].radius
    for body in scene.bodies:
        assert body.path[-1][1] - radius == pytest.approx(80 - 19.62)


def test_a_range_keeps_its_measured_landing() -> None:
    text = (
        "Two balls start 20 m above the ground. One is dropped and the other is thrown "
        "horizontally at 5 m/s at the same time. How far from the base of the cliff does the "
        "thrown one land?"
    )
    intent = extract_physics_intent(text)
    assert intent is not None
    (scene,) = solve_physics(intent).simulation_specs
    assert any((vector.label or "").startswith("R =") for vector in scene.vectors or ())
    assert scene.bodies[0].path[-1][0] == pytest.approx(10.096, abs=0.01)


def test_a_level_launch_beside_a_drop_leaves_from_the_ledge() -> None:
    from app.modules.physics.solvers.motion_scenes import vertical_scene

    scene = vertical_scene(20, 0, 9.81, 2.02, ground=True, beside=[(0.0, "a"), (5.0, "b")])
    assert scene is not None
    dropped, launched = scene.bodies
    assert launched.path[0][0] == 0 and dropped.path[0][0] > 0
    assert launched.path[-1][0] == pytest.approx(5 * 2.02)


def test_head_on_motion_is_drawn_when_asked() -> None:
    text = (
        "Two trains 300 m apart head toward each other at 20 m/s and 10 m/s. How long until "
        "they meet? Animate it."
    )
    intent = extract_physics_intent(text)
    assert intent is not None
    result = solve_physics(intent)
    (scene,) = result.simulation_specs
    first, second = scene.bodies
    assert first.path[0][0] == 0 and second.path[0][0] == 300
    assert first.path[-1][0] == pytest.approx(second.path[-1][0]) == pytest.approx(200)
