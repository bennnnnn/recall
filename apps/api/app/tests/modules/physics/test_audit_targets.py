"""Audit controls exercise the same extracted intents and blocks as direct replies."""

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.chain_solve import solve_chain
from app.modules.physics.cross_check import ReadAsk, solver_answers, verdict
from app.modules.physics.direct import maybe_direct_physics_reply

_LIFT = "A crane lifts a 250 kg beam through 15 m at constant speed. Take g = 9.8 m/s². "


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("A 10 N force acts opposite to a displacement of 5 m. Find the work done.", -50),
        ("A 10 N force acts opposite the displacement of 5 m. Find the work done.", -50),
        ("A 10 N force acts perpendicular to a displacement of 5 m. Find the work done.", 0),
        ("A 10 N force acts parallel to a displacement of 5 m. Find the work done.", 50),
        ("A 10 N force acts at 90 degrees to a displacement of 5 m. Find the work done.", 0),
        (
            "A 10 N force acts at 270 degrees to a displacement of 5 m, perpendicular "
            "to the displacement. Find the work done.",
            0,
        ),
        (
            "A car slows from 24 m/s to 6 m/s in 3 s. Find the magnitude of its acceleration.",
            6,
        ),
        ("A car slows from 24 m/s to 6 m/s in 3 s. Find its acceleration.", -6),
        ("A car slows from 24 m/s to 6 m/s in 3 s. Find its acceleration magnitude.", 6),
        (_LIFT + "Find the work done by the crane.", 36750),
        (_LIFT + "Find the total work done by the crane.", 36750),
        (
            _LIFT.replace("at constant speed", "without accelerating")
            + "Find the work by the crane.",
            36750,
        ),
        (_LIFT + "Find the total work done by gravity.", -36750),
        (_LIFT + "Find the work done by the gravitational force.", -36750),
        (_LIFT + "Find the work done by gravity.", -36750),
        (_LIFT + "Find the net work done on the beam.", 0),
        (_LIFT.replace("lifts", "lowers") + "Find the work done by gravity.", 36750),
        (_LIFT.replace("lifts", "lowers") + "Find the work done by the crane.", -36750),
        (
            "A 50 kg student climbs 3 m of stairs. How much work does she do against gravity?",
            1471.5,
        ),
        (
            "A box moves 5 m toward the opposite wall under a 10 N force in the direction "
            "of motion. Find the work done.",
            50,
        ),
        (
            "A 2 kg block starts at rest. A 6 N net force acts for 4 s. "
            "Find the kinetic energy of the block.",
            144,
        ),
        ("A runner runs one full lap of a 120 m track in 20 s. Find her average velocity.", 0),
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


@pytest.mark.parametrize("motion", ["while speeding up", "not at constant speed"])
def test_height_alone_does_not_determine_crane_work(motion: str) -> None:
    question = _LIFT.replace("at constant speed", motion)
    assert extract_physics_intent(question + "Find the work done by the crane.") is None
    assert extract_physics_intent(question + "Find the net work done on the beam.") is None


def test_chained_magnitude_only_changes_its_own_requested_answer() -> None:
    question = (
        "A car slows from 24 m/s to 6 m/s in 3 s. "
        "Find the magnitude of its acceleration and the distance travelled."
    )
    block = solve_chain(question, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None
    acceleration, distance = block.physics_parts
    assert acceleration.answer_values == (6,)
    assert distance.answer_values == (45,)


def test_atwood_magnitude_keeps_the_auxiliary_tension() -> None:
    question = "An Atwood machine has masses 3 kg and 5 kg. Find the magnitude of acceleration."
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None
    assert block.answer_values == pytest.approx((2.4525, 36.7875))


def test_only_the_requested_suvat_quantity_becomes_a_magnitude() -> None:
    question = (
        "A car slows from 24 m/s to 6 m/s in 3 s. "
        "Find the magnitude of its displacement and its acceleration."
    )
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None
    displacement, acceleration = block.physics_parts
    assert displacement.answer_values == (45,)
    assert acceleration.answer_values == (-6,)


def test_a_magnitude_suffix_does_not_apply_to_the_next_part() -> None:
    question = (
        "A car slows from 24 m/s to 6 m/s in 3 s. "
        "Find its displacement magnitude and its acceleration."
    )
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None
    displacement, acceleration = block.physics_parts
    assert displacement.answer_values == (45,)
    assert acceleration.answer_values == (-6,)


@pytest.mark.parametrize(
    "instruction", ["Ignore friction.", "Neglect air resistance.", "Buoyancy is negligible."]
)
def test_vertical_work_allows_an_explicitly_neglected_force(instruction: str) -> None:
    question = _LIFT + instruction + " Find the work done by the crane."
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None and block.answer_values == (36750,)


def test_an_active_extra_force_prevents_checking_crane_work() -> None:
    question = _LIFT + "Do not neglect friction. Find the work done by the crane."
    assert extract_physics_intent(question) is None


def test_a_later_magnitude_request_preserves_the_earlier_signed_result() -> None:
    question = (
        "A car slows from 24 m/s to 6 m/s in 3 s. "
        "Find its acceleration and the magnitude of its displacement."
    )
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None
    acceleration, displacement = block.physics_parts
    assert acceleration.answer_values == (-6,)
    assert displacement.answer_values == (45,)


def test_braking_force_compares_its_signed_component() -> None:
    question = "A 1200 kg car slows from 20 m/s to rest in 4 s. What is the average braking force?"
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None and block.answer_values == (6000,)
    assert verdict(solver_answers(block), [ReadAsk("N", ((-6000, -6000),))]) == "agree"


@pytest.mark.parametrize(
    ("question", "distance"),
    [
        (
            "An object is 20 cm from a diverging lens of focal length -10 cm. Find the image distance.",
            20 / 3,
        ),
        (
            "An object is 6 cm from a converging lens of focal length 8 cm. Find the image distance.",
            24,
        ),
    ],
)
def test_virtual_image_distance_keeps_its_signed_comparison(question: str, distance: float) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None
    assert block.answer_values == pytest.approx((distance,))
    assert verdict(solver_answers(block), [ReadAsk("cm", ((-distance, -distance),))]) == "agree"


def test_lowering_does_not_draw_a_beam_below_ground() -> None:
    question = _LIFT.replace("lifts", "lowers") + "Find the work done by the crane."
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None and block.answer_values == (-36750,)
    assert not block.canonical_fences


def test_magnitude_does_not_hide_an_impossible_negative_mass() -> None:
    question = "A force of -10 N gives an acceleration of 2 m/s². Find the magnitude of the mass."
    intent = extract_physics_intent(question)
    assert intent is not None
    assert build_verified_physics_block(intent, Settings(_env_file=None)) is None  # type: ignore[call-arg]


def test_impulse_compares_its_signed_component_while_displaying_the_direction() -> None:
    question = "A 0.2 kg ball hits a wall at 10 m/s and rebounds at 8 m/s. Find the impulse."
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None
    assert block.answer_values == pytest.approx((3.6,))
    assert verdict(solver_answers(block), [ReadAsk("N*s", ((-3.6, -3.6),))]) == "agree"


@pytest.mark.parametrize(
    "question",
    [
        "A runner completes one full lap of a 120 m track in 20 s. "
        "Find her average velocity over the first half of the lap.",
        "A 2 kg solid cylinder starts at rest and rolls without slipping. "
        "A constant 6 N net force acts for 4 s. Find its total kinetic energy.",
        "A 2 kg block starts at rest. A net force of 6 N decreases linearly to zero over 4 s. "
        "Find its kinetic energy.",
    ],
)
def test_simple_energy_and_velocity_laws_decline_a_different_target(question: str) -> None:
    assert extract_physics_intent(question) is None


def test_direct_physics_answer_only_keeps_each_part_in_order() -> None:
    question = (
        "A car slows from 24 m/s to 6 m/s in 3 s. "
        "Find the magnitude of its displacement and its acceleration, just the answers."
    )
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None
    reply = maybe_direct_physics_reply(block, question)
    assert reply is not None
    first, second = block.physics_parts
    assert reply.count("```answer") == 2
    assert f"**Answer (a)**\n\n```answer\n{first.display_answer}\n```" in reply
    assert f"**Answer (b)**\n\n```answer\n{second.display_answer}\n```" in reply
    assert reply.index("**Answer (a)**") < reply.index("**Answer (b)**")
    assert "**Given**" not in reply and "**Solution**" not in reply


@pytest.mark.parametrize(
    "instruction", ["Just the answer and unit.", "Give only the answer with its unit."]
)
def test_current_and_unit_only_survive_finalization_without_a_circuit(instruction: str) -> None:
    from app.modules.physics.fence import validate_physics_fences

    question = f"A 6 ohm resistor has 12 V across it. What is the current? {instruction}"
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None and block.canonical_fences
    reply = maybe_direct_physics_reply(block, question)
    assert reply == f"```answer\n{block.display_answer}\n```"
    final = validate_physics_fences(reply, verified=block, user_text=question)
    assert final.strip() == f"**Answer**\n\n```answer\nverified: true\n{block.display_answer}\n```"


# The direction of travel comes from the words that move the body: "lower" is a motion only as a
# verb with an object, so "the lower deck" or "the lower camp" is a place (a climb up from it was
# read as a descent and verified with the wrong sign, 2026-12-17), and "falls", "drops", "walks
# down", "climbs", "ascends" and "rises" are read, while "slows down" or "speeds up" are not.
@pytest.mark.parametrize(
    ("question", "down"),
    [
        ("A man carries the 2.5 kg box down 4 m. How much work does gravity do?", True),
        ("A 5 kg bucket is let down 5 m into a well. How much work does gravity do?", True),
        ("She goes to class. Write it down: how much work lifts 2 kg by 3 m?", False),
        ("A 5 kg box is lifted 2 m. Round down: how much work does gravity do?", False),
    ],
)
def test_vertical_work_down_counts_only_after_a_motion_verb(question: str, down: bool) -> None:
    from app.modules.physics.vertical_work import downward_displacement

    assert downward_displacement(question, 0, len(question)) is down


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            "A 50 kg student climbs 3 m of stairs from the lower deck. How much work does she do against gravity?",
            1471.5,
        ),
        (
            "A 5 kg box is carried up the stairs from the lower floor, a height of 3 m. How much work is done against gravity?",
            147.15,
        ),
        (
            "A 80 kg hiker climbs 150 m from the lower camp to the summit. How much work does gravity do on the hiker?",
            -117720,
        ),
        (
            "A 10 kg box is lifted 2 m from the lower shelf. How much work is done against gravity?",
            196.2,
        ),
        (
            "A 60 kg student walks down the stairs, a drop of 4 m. How much work does gravity do on her?",
            2354.4,
        ),
        ("A 5 kg crate is dropped 2 m onto the lower deck. How much work does gravity do?", 98.1),
        (
            "A worker lowers a 15 kg box 1.2 m to the floor at constant speed. How much work does gravity do on the box?",
            176.58,
        ),
        (
            "An elevator of mass 800 kg slows down as it rises 10 m. How much work does gravity do on it?",
            -78480,
        ),
        ("A 70 kg climber ascends 300 m. How much work does she do against gravity?", 206010),
        # "Lower" is the verb wherever no place word comes before it.
        (
            "Workers lower 15 kg through 2 m at constant speed. Find the work done by gravity.",
            294.3,
        ),
        (
            "A crane is used to lower 500 kg of steel 10 m. How much work does gravity do on the steel?",
            49050,
        ),
        ("You lower your 5 kg backpack 2 m. How much work does gravity do on it?", 98.1),
        # Down on a rope, a depth and an instruction are no travel of the body.
        (
            "A worker pulls down on a rope to hoist a 20 kg bucket 5 m. How much work is done against gravity?",
            981,
        ),
        (
            "A 10 kg box is lifted 2 m. How much work is done against gravity? Round down to the nearest joule.",
            196.2,
        ),
        # A bare "down" moves no body: only a motion verb's does (review of #3108, round 2).
        (
            "A 60 kg student takes the stairs to the third floor, 9 m. Break it down step by "
            "step: how much work did she do against gravity?",
            5297.4,
        ),
        (
            "A 60 kg student climbs the stairs, 9 m. Write it down: how much work did she do "
            "against gravity?",
            5297.4,
        ),
        ("A 70 kg climber climbs back down 20 m. How much work does gravity do on him?", 13734),
    ],
)
def test_vertical_work_reads_the_direction_of_travel(question: str, expected: float) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    assert block is not None
    assert block.answer_values[0] == pytest.approx(expected, rel=1e-3)


# Up and down together, or a pull out after a fall, leave the sign unread: no checked answer.
# The same question without the clause that moves it the other way is answered.
@pytest.mark.parametrize(
    ("question", "one_way", "expected"),
    [
        (
            "A 10 kg sack is raised 4 m by a pulley while the rope is pulled down. How much work is done against gravity?",
            "A 10 kg sack is raised 4 m by a pulley. How much work is done against gravity?",
            392.4,
        ),
        (
            "A 70 kg climber falls 8 m into a crevasse and is pulled out by a rope. How much work does gravity do on him?",
            "A 70 kg climber falls 8 m into a crevasse. How much work does gravity do on him?",
            5493.6,
        ),
    ],
)
def test_vertical_work_with_both_directions_is_not_checked(
    question: str, one_way: str, expected: float
) -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    answered = extract_physics_intent(one_way)
    assert answered is not None
    block = build_verified_physics_block(answered, settings)
    assert block is not None
    assert block.answer_values[0] == pytest.approx(expected, rel=1e-3)
    intent = extract_physics_intent(question)
    assert intent is None or build_verified_physics_block(intent, settings) is None
