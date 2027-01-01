"""Signed motion through the same reader, calculation and answer as homework."""

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.solver import solve_physics

_BRAKING = "A car at -12 m/s brakes at 3 m/s². "
_TURNING = "An object with initial velocity -12 m/s has constant acceleration +3 m/s². "


def _intent(question: str) -> PhysicsIntent:
    intent = extract_physics_intent(question)
    assert intent and intent.kind == "suvat"
    return intent


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (_BRAKING + "What is its final speed after 2 s?", "6 m/s"),
        (_BRAKING + "How fast is it going after 2 s?", "6 m/s"),
        (_BRAKING + "Find its final velocity after 2 s.", "-6 m/s"),
        (_BRAKING + "Find its velocity after a displacement of -18 m.", "-6 m/s"),
        (_BRAKING + "Find the velocity after a distance of 18 m.", "-6 m/s"),
        (_TURNING + "Find the velocity after a distance of 30 m.", "6 m/s"),
        (_TURNING + "Find its final velocity after 6 seconds.", "6 m/s"),
        (_TURNING + "Find its speed after a displacement of -18 m.", "6 m/s"),
        (_BRAKING + "Find its final velocity after 6 seconds.", "0 m/s"),
    ],
)
def test_motion_answer(question: str, expected: str) -> None:
    _assert_answer(question, expected)


def _assert_answer(question: str, expected: str) -> None:
    block = build_verified_physics_block(_intent(question), Settings(physics_enabled=True))
    assert block and block.canonical_answer == expected


def test_braking_constraint_is_carried_to_the_explanation() -> None:
    from app.modules.physics.direct import maybe_direct_physics_reply

    q = _BRAKING + "What is its final speed after 2 s?"
    block = build_verified_physics_block(_intent(q), Settings(physics_enabled=True))
    assert block and "stays at rest" in block.text
    reply = maybe_direct_physics_reply(block, q)
    assert reply and "stays at rest" in reply and "(final speed)" in reply


def test_braking_time_uses_two_magnitudes() -> None:
    result = solve_physics(_intent(_BRAKING + "Find its final velocity after 6 seconds."))
    assert r"\frac{12}{3}" in result.substitutions[0]


def test_speed_graph_includes_the_turn_even_between_samples() -> None:
    result = solve_physics(_intent(_TURNING + "What is its final speed after 6 s?"))
    (graph,) = result.graph_specs
    assert graph.quantity == "speed" and graph.y_label == "|v| (m/s)"
    assert graph.points and [4.0, 0.0] in graph.points
    assert graph.points[0] == [0.0, 12.0] and graph.points[-1] == [6.0, 6.0]
    assert all(value >= 0 for _, value in graph.points)


def test_multipart_speed_and_distance() -> None:
    intent = _intent(_BRAKING + "Find its final speed and distance after 2 s.")
    block = build_verified_physics_block(intent, Settings(physics_enabled=True))
    assert block and [part.answer for part in block.physics_parts] == ["6 m/s", "18 m"]
    assert block.physics_parts[0].title == "Final speed"


@pytest.mark.parametrize(
    "question",
    [
        _BRAKING + "Find the velocity after a distance of 30 m.",
        _BRAKING + "Find its velocity after a displacement of 18 m.",
    ],
)
def test_unreachable_velocity(question: str) -> None:
    assert build_verified_physics_block(_intent(question), Settings(physics_enabled=True)) is None


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("A car at 20 m/s experiences a constant 2 m/s² deceleration for 5 s.", "10 m/s"),
        ("After braking, a car moves at 6 m/s with acceleration +2 m/s² for 3 s.", "12 m/s"),
        ("A ball at 10 m/s decelerates at 2 m/s² for 8 s on a frictionless incline.", "-6 m/s"),
    ],
)
def test_rate_context_survives_normalization(question: str, expected: str) -> None:
    _assert_answer(question + " Find the final velocity.", expected)


def test_reversal_after_deceleration_on_an_incline() -> None:
    import json

    from app.modules.physics.scene_drawing.motion_graph import described_motion

    q = "A ball at 10 m/s decelerates at 2 m/s² for 8 s on a frictionless incline."
    stage = {"from": "10 m/s", "time": "8 s", "acceleration": "-2 m/s²"}
    description = json.dumps(dict(kind="motion", graphs=["velocity", "distance"], stages=[stage]))
    v, d = described_motion(description, [q])
    assert v.points and v.points[-1] == [8, -6]
    assert d.points and d.points[-1] == [8, 34]


def test_two_visits_keep_both_results_in_the_answer() -> None:
    from app.modules.physics.direct import maybe_direct_physics_reply

    q = _TURNING + "Find its velocity after a displacement of -18 m."
    block = build_verified_physics_block(_intent(q), Settings(physics_enabled=True))
    assert block and block.canonical_answer == "-6 m/s at 2 s and 6 m/s at 6 s"
    reply = maybe_direct_physics_reply(block, q)
    assert reply and "at 2 s" in reply and "at 6 s" in reply
    assert r"\sqrt" not in reply


def test_turn_changes_the_law_and_the_label_in_the_working() -> None:
    from app.modules.physics.direct import maybe_direct_physics_reply

    q = _TURNING + "Find the velocity after a distance of 30 m."
    block = build_verified_physics_block(_intent(q), Settings(physics_enabled=True))
    reply = maybe_direct_physics_reply(block, q)
    assert reply and "distance" in reply and "displacement" not in reply
    assert r"\sqrt{2|a|d - v_i^2}" in reply and r"\sqrt{v_i^2 + 2as}" not in reply


@pytest.mark.parametrize(
    "asked",
    [
        "Find the velocity after a distance of 30 m.",
        "Find the velocity after a displacement of -30 m.",
        "Find its speed after 30 m.",
    ],
)
def test_no_second_reading_answers_what_braking_never_reaches(asked: str) -> None:
    from app.modules.physics.prompt import solve_physics_request

    _, block = solve_physics_request(_BRAKING + asked, Settings(physics_enabled=True), True)
    assert block is None
