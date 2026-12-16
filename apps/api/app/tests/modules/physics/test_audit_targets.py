"""Audit controls exercise the same extracted intents and blocks as direct replies."""

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.direct import maybe_direct_physics_reply

_LIFT = "A crane lifts a 250 kg beam through 15 m at constant speed. Take g = 9.8 m/s². "


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("A 10 N force acts opposite to a displacement of 5 m. Find the work done.", -50),
        ("A 10 N force acts perpendicular to a displacement of 5 m. Find the work done.", 0),
        ("A 10 N force acts parallel to a displacement of 5 m. Find the work done.", 50),
        ("A 10 N force acts at 90 degrees to a displacement of 5 m. Find the work done.", 0),
        (
            "A car slows from 24 m/s to 6 m/s in 3 s. Find the magnitude of its acceleration.",
            6,
        ),
        ("A car slows from 24 m/s to 6 m/s in 3 s. Find its acceleration.", -6),
        ("A car slows from 24 m/s to 6 m/s in 3 s. Find its acceleration magnitude.", 6),
        (_LIFT + "Find the work done by the crane.", 36750),
        (_LIFT + "Find the work done by gravity.", -36750),
        (_LIFT + "Find the net work done on the beam.", 0),
        (_LIFT.replace("lifts", "lowers") + "Find the work done by gravity.", 36750),
        (_LIFT.replace("lifts", "lowers") + "Find the work done by the crane.", -36750),
    ],
)
def test_direct_physics_answers_the_requested_target(question: str, expected: float) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None
    assert block.answer_values == (expected,)
    assert maybe_direct_physics_reply(block, question) is not None


@pytest.mark.parametrize(
    "direction", ["not parallel", "opposite at 30 degrees", "parallel and opposite"]
)
def test_conflicting_direction_cannot_default_to_parallel(direction: str) -> None:
    question = f"A 10 N force acts {direction} to a displacement of 5 m. Find the work done."
    assert extract_physics_intent(question) is None


def test_height_alone_does_not_determine_crane_work() -> None:
    question = _LIFT.replace("at constant speed", "while speeding up")
    assert extract_physics_intent(question + "Find the work done by the crane.") is None
    assert extract_physics_intent(question + "Find the net work done on the beam.") is None
