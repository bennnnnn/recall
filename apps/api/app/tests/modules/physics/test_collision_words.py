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
        (
            "A 3 kg cart moving left at 4 m/s sticks to a 1 kg cart at rest. Find the final velocity.",
            "3 m/s left",
        ),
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


@pytest.mark.parametrize(
    "direction,opposite", [("right", "left"), ("west", "east"), ("north", "south")]
)
def test_direction_and_magnitude_preserve_the_same_track(direction: str, opposite: str) -> None:
    from app.modules.physics.collision_change import collision_reversal
    from app.modules.physics.direct import format_direct_physics_working

    problem = (
        f"A cart of mass 2 kg moving {direction} at 6 m/s collides with a stationary cart "
        "of mass 4 kg. They stick together. What is their velocity after impact? "
        "Animate the collision and label the masses and velocities."
    )
    changed = collision_reversal(problem)
    assert changed and collision_reversal(changed) == problem
    assert _answer(problem) == (f"2 m/s {direction}", 2)
    assert _answer(changed) == (f"2 m/s {opposite}", 2)
    sign = 1 if opposite == "east" else -1
    for ask in ("velocity", "speed"):
        intent = extract_physics_intent(changed.replace("velocity", ask))
        assert intent and intent.physics_params
        assert intent.physics_params["v1"] == sign * 6 and intent.physics_params["v2"] == 0
        block = build_verified_physics_block(intent, _SETTINGS)
        assert block
        if ask == "speed":
            assert block.canonical_answer == "2 m/s"
        else:
            assert block.comparison_values == (sign * 2,)
        working = format_direct_physics_working(block)
        assert working and r"-2\,\mathrm{m/s}\ \text" not in working
        assert r"-2\,\mathrm{m/s}\ \text" not in (block.physics_working or "")
        scene = block.canonical_fences[0]
        a, b = scene["bodies"]
        assert [a["label"], b["label"]] == ["2 kg", "4 kg"]
        assert sign * (a["path"][1][0] - a["path"][0][0]) > 0
        assert b["path"][0] == b["path"][1]
        for body in (a, b):
            assert sign * (body["path"][-1][0] - body["path"][-2][0]) > 0


@pytest.mark.parametrize(
    "problem,expected",
    [
        (
            "A 2 kg cart moving at -6 m/s sticks to a 4 kg cart at rest. Find their velocity.",
            "2 m/s",
        ),
        (
            "A 4 kg cart at rest is hit by a 2 kg cart moving west at 6 m/s. They stick together. Find their final velocity.",
            "2 m/s east",
        ),
        (
            "A 2 kg cart moving east at 6 m/s collides elastically with a 4 kg cart at rest. Find their final velocities.",
            "2 m/s east and 4 m/s west",
        ),
        (
            "A 2 kg cart moving east at 6 m/s sticks to a 4 kg cart moving west at 2 m/s. Find their final velocity.",
            None,
        ),
        (
            "A 2 kg cart moving at 6 m/s sticks to a 4 kg cart at rest. Find their final speed.",
            None,
        ),
    ],
)
def test_only_one_bound_initial_velocity_can_change(problem: str, expected: str | None) -> None:
    from app.modules.physics.collision_change import collision_reversal

    changed = collision_reversal(problem)
    if expected is None:
        assert changed is None
    else:
        assert changed and _answer(changed) == (expected, 2)


def test_chain_replays_only_the_recomputed_scene_and_answer() -> None:
    from app.modules.physics.fence import scene_fence
    from app.modules.physics.followup import motion_change_options
    from app.services.stem.answer_fence import verified_answer_fence

    problem = (
        "A 2 kg cart moving east at 6 m/s sticks to a 4 kg cart at rest. Find their final velocity."
    )
    changed = problem.replace("east", "west")

    def reply(text: str) -> str:
        intent = extract_physics_intent(text)
        assert intent
        block = build_verified_physics_block(intent, _SETTINGS)
        assert block and block.display_answer
        return (
            verified_answer_fence(block.display_answer)
            + "\n"
            + scene_fence(block.canonical_fences[0])
        )

    chat = [("user", problem), ("assistant", reply(problem))]
    assert motion_change_options(chat) == (problem, changed)
    chat.append(("user", "Make it come from the other side."))
    saved = reply(changed)
    assert motion_change_options([*chat, ("assistant", saved)]) == (changed, problem)
    assert motion_change_options([*chat, ("assistant", saved.replace("2 kg", "8 kg"))]) is None


@pytest.mark.parametrize("axis", ["west", "south", "left", "north", "east", "right"])
def test_two_moving_bodies_keep_the_direction_in_the_answer(axis: str) -> None:
    text = (
        f"A 1500 kg truck moving {axis} at 20 m/s hits the back of a 1000 kg car moving "
        f"{axis} at 10 m/s and they stick together. What is their final velocity?"
    )
    assert _answer(text) == (f"16 m/s {axis}", 2)


@pytest.mark.parametrize("asked", ["speed", "velocity"])
def test_negative_working_names_its_positive_direction(asked: str) -> None:
    from app.core.config import get_settings
    from app.modules.physics.direct import format_direct_physics_working
    from app.modules.physics.prompt import solve_physics_request

    question = (
        "A 1500 kg truck moving {way} at 20 m/s hits the back of a 1000 kg car moving {way} at "
        f"10 m/s and they stick together. What is their final {asked}?"
    )
    for way, said in (("west", True), ("east", False)):
        _, block = solve_physics_request(question.format(way=way), get_settings(), True)
        working = format_direct_physics_working(block) if block else None
        assert working
        assert ("Taking east as positive." in working) is said


@pytest.mark.parametrize(("way", "row"), [("west", "= -16"), ("east", "= 16")])
def test_a_converted_row_keeps_the_sign_of_its_working(way: str, row: str) -> None:
    from app.core.config import get_settings
    from app.modules.physics.block import build_verified_physics_block
    from app.modules.physics.extract import extract_physics_intent

    intent = extract_physics_intent(
        f"A 1500 kg truck moving {way} at 20 m/s hits the back of a 1000 kg car moving {way} at "
        "10 m/s and they stick together. What is their final velocity in km/h?"
    )
    assert intent is not None
    block = build_verified_physics_block(intent, get_settings())
    assert block is not None and block.canonical_answer == f"57.60 km/h {way}"
    shown = block.physics_substitutions[-1]
    assert row in shown and ("-57.60" in shown) is (way == "west")


@pytest.mark.parametrize(("way", "step"), [("west", True), ("east", False)])
def test_a_speed_asked_of_a_signed_working_gets_its_last_step(way: str, step: bool) -> None:
    from app.core.config import get_settings
    from app.modules.physics.prompt import solve_physics_request

    _, block = solve_physics_request(
        f"A 2 kg cart moving {way} at 6 m/s sticks to a 4 kg cart at rest. Find their final speed.",
        get_settings(),
        True,
    )
    assert block is not None and block.canonical_answer == "2 m/s"
    assert ("|v_f| = 2" in block.physics_substitutions[-1]) is step
    working = block.physics_working or ""
    assert ("= -2\\,\\mathrm{m/s}$" in working) is step
    assert "4\\,\\mathrm{kg}" in working  # every substituted number keeps its unit
