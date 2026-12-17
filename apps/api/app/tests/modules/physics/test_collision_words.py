"""Collisions told in the words students use: a contact verb, an identical body, "1D", a stated
axis. Each is read through the collision grammar and drawn by the one collision scene; each
look-alike stays what it was."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent

_SETTINGS = Settings(math_tools_enabled=True)


def _answer(text: str) -> tuple[str | None, int]:
    """The verified answer and how many bodies its collision scene moves (0 for none)."""
    intent = extract_physics_intent(text)
    if intent is None:
        return None, 0
    block = build_verified_physics_block(intent, _SETTINGS)
    if block is None:
        return None, 0
    fences = [fence for fence in (block.canonical_fence, *block.canonical_fences) if fence]
    scenes = [fence for fence in fences if fence.get("type") == "collision"]
    return block.canonical_answer, len(scenes[0].get("bodies") or []) if scenes else 0


@pytest.mark.parametrize(
    "text,answer",
    [
        # QA turn 13.
        (
            "Animate two carts on a level track: a 2 kg cart going right at 3 m/s sticks to a "
            "1 kg cart at rest. How fast do they move together?",
            "2 m/s",
        ),
        # QA turn 79: an identical cart, "head-on", "1D".
        (
            "A 1 kg cart at 6 m/s hits an identical stationary cart head-on in a perfectly "
            "elastic 1D collision. Animate both carts and predict their final velocities.",
            "0 m/s and 6 m/s",
        ),
        # QA turn 295: the stated axis is the reader's own.
        (
            "A 2 kg cart moving right at 4 m/s sticks to a 2 kg cart moving left at 2 m/s. "
            "Animate it with right positive. What's the final velocity?",
            "1 m/s",
        ),
        (
            "A 60 kg skater moving at 3 m/s joins a 40 kg skater at rest and they move off "
            "together. Find their speed.",
            "1.80 m/s",
        ),
        (
            "A 2 kg railway wagon at 5 m/s couples with a 3 kg wagon at rest. "
            "Find the final velocity.",
            "2 m/s",
        ),
        (
            "A 1 kg cart moving at 4 m/s hits an identical cart moving at 2 m/s in the same "
            "direction and they stick together. Find their velocity.",
            "3 m/s",
        ),
        (
            "A 2 kg cart moving east at 4 m/s collides with a 1 kg cart at rest and they stick "
            "together. Taking east as positive, find the final velocity.",
            "2.67 m/s",
        ),
    ],
)
def test_collision_wording_reads_and_draws_both_bodies(text: str, answer: str) -> None:
    assert _answer(text) == (answer, 2)


@pytest.mark.parametrize(
    "text",
    [
        # A stated axis against the reader's own signs: declined, never a flipped sign.
        "A 2 kg cart moving right at 4 m/s sticks to a 2 kg cart moving left at 2 m/s. "
        "Take left as positive. What is the final velocity?",
        "A 2 kg cart moving east at 4 m/s collides with a 1 kg cart at rest and they stick "
        "together. Taking west as positive, find the final velocity.",
    ],
)
def test_collision_against_the_stated_axis_declines(text: str) -> None:
    assert _answer(text) == (None, 0)


@pytest.mark.parametrize(
    "text",
    [
        # Review of #3109: told by a contact verb, unread by the collision reader, the generic
        # reader took it and dropped the directions: 3.20 m/s for 0.80 m/s.
        "A 0.2 kg ball moving at 5 m/s sticks to a 0.3 kg ball moving at 2 m/s toward it. "
        "Find their common velocity.",
        # 3 m/s with no sign, the scene moving right, for a cart moving left.
        "A 3 kg cart moving left at 4 m/s sticks to a 1 kg cart at rest. Find the final velocity.",
    ],
)
def test_contact_collision_the_reader_cannot_bind_declines(text: str) -> None:
    assert _answer(text) == (None, 0)


@pytest.mark.parametrize(
    "text,answer",
    [
        # A contact verb with nothing moving is no collision.
        ("A 0.1 kg magnet sticks to a 2 kg steel door. What is the weight of the magnet?", None),
        # A contact verb and one mass: no collision, and still p = mv.
        ("A 2 kg magnet moving at 1 m/s sticks to a fridge. Find its momentum.", "2 kg·m/s"),
        # An identical body in a question the collision reader cannot bind stays p = mv.
        (
            "A 2 kg ball at 3 m/s hits an identical ball. Find the momentum of the first ball.",
            "6 kg·m/s",
        ),
    ],
)
def test_collision_wording_look_alikes_keep_their_reading(text: str, answer: str | None) -> None:
    assert _answer(text) == (answer, 0)
