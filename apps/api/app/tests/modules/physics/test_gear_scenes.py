"""Meshed wheels have one clock and opposite angular velocities."""

import json
import math

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.schemas import SimulationBlockSpec


@pytest.mark.parametrize(
    ("setup", "drive", "driven", "speed"),
    [
        (
            "Two meshing gears have 12 and 48 teeth. The smaller gear rotates clockwise at 120 rpm.",
            12,
            48,
            -120,
        ),
        ("A 30-tooth gear rotating counterclockwise at 60 rpm drives a 15-tooth gear.", 30, 15, 60),
        (
            "A gear with 15 teeth drives one with 45 teeth. If the driver rotates clockwise at 90 rpm, what is the output?",
            15,
            45,
            -90,
        ),
        (
            "Two meshing gears have 48 and 12 teeth. The larger gear rotates clockwise at 30 rpm.",
            48,
            12,
            -30,
        ),
        (
            "A 24-tooth gear drives a 24-tooth gear. The driver turns clockwise at 20 rpm.",
            24,
            24,
            -20,
        ),
    ],
)
def test_equal_pitch_displacements(setup: str, drive: int, driven: int, speed: int) -> None:
    q = setup + " Animate the gears."
    (fence,) = problem_fences([], q, [], True)
    s = SimulationBlockSpec.model_validate(json.loads(fence.splitlines()[1]))
    a, b = s.bodies
    assert a.gear and b.gear
    assert (a.gear.teeth, b.gear.teeth) == (drive, driven)
    assert s.title and f"{abs(speed) * drive / driven:g} rpm" in s.title
    assert len(a.path) == len(b.path) > 32
    assert a.path[1][1] * speed > 0
    for p, r in zip(a.path, b.path, strict=True):
        angles = []
        for point, gear in [(p, a.gear), (r, b.gear)]:
            dx = point[0] - gear.centre[0]
            dy = point[1] - gear.centre[1]
            assert math.hypot(dx, dy) == pytest.approx(gear.teeth * 0.7, rel=3e-5)
            angles.append(math.atan2(dy, dx))
        # A tooth on the driver faces a gap on the driven wheel, through the sweep.
        assert math.cos(drive * angles[0] + driven * (angles[1] - math.pi)) == pytest.approx(
            -1, abs=1e-5
        )
    assert not problem_fences([], q, ["An earlier speed."], True)
    assert not problem_fences([], q, [], False)


@pytest.mark.parametrize(
    "setup",
    [
        "A 12-tooth gear rotates clockwise at 50 rpm and drives an internal 24-tooth gear.",
        "A 12-tooth gear rotates clockwise at 50 rpm and drives a 24-tooth gear and a 32-tooth gear.",
        "A 12-tooth gear rotates clockwise at 50 rpm and drives a 24-tooth gear at 70 rpm.",
        "A 12-tooth gear drives a 24-tooth gear. The output rotates clockwise at 60 rpm.",
        "A 12-tooth gear drives a 24-tooth gear. It rotates at 30 rpm.",
        "Two gears have 12 and 24 teeth. One rotates clockwise at 30 rpm.",
        "Two meshing gears have 12 and 24 teeth. The smaller gear is not rotating clockwise at 30 rpm.",
        "A 12-tooth gear drives a 24-tooth gear. The driver spins at 60 rpm. Is the output clockwise?",
        "A 12.5-tooth gear rotating clockwise at 50 rpm drives a 24-tooth gear.",
    ],
)
def test_do_not_guess_unspecified_or_incompatible_train(setup: str) -> None:
    assert not problem_fences([], setup + " Animate the gears.", [], True)


@pytest.mark.asyncio
async def test_picture_explains_unsigned_speeds() -> None:
    from app.core.config import Settings
    from app.modules.physics.prompt import build_physics_augmentation

    setup = "A gear with 15 teeth drives one with 45 teeth. If the driver rotates clockwise at 90 rpm, what is the output?"
    note, block, _, _ = await build_physics_augmentation(
        setup + " Draw the meshing gears.", Settings(), needs_subject=True
    )
    assert block and block.canonical_fence and block.picture_only and not block.allow_direct
    assert note and "CCW at 30 rpm" in note and "magnitude" in note
    _, plain, _, _ = await build_physics_augmentation(setup, Settings(), needs_subject=True)
    assert plain is None


def test_gear_marker_cannot_leave_its_wheel() -> None:
    from app.modules.physics.schemas import SimulationBody
    from app.modules.physics.schemas.simulation import SimulationGear

    with pytest.raises(ValueError, match="pitch circle"):
        SimulationBody(gear=SimulationGear(centre=(0, 0), teeth=12), path=[[8, 0], [0, 13]])


def test_rotation_clause_and_requested_object() -> None:
    base = "A 12-tooth gear rotates at 60 rpm clockwise and drives a 24-tooth gear. "
    (fence,) = problem_fences([], base + "Animate the gears.", [], True)
    assert "30 rpm CCW" in fence
    for other in [
        "Plot output speed against input speed.",
        "Draw a free-body diagram of the driven gear.",
    ]:
        assert not problem_fences([], base + other, [], True)
    pair = "Two meshing gears have 12 and 48 teeth. The smaller gear rotates clockwise"
    for clause in [
        ", while the larger gear rotates at 30 rpm.",
        " at 60 rpm. The larger gear drives a 36-tooth gear.",
    ]:
        assert not problem_fences([], pair + clause + " Animate the gears.", [], True)


def test_the_other_wheels_sense_must_fit_the_mesh() -> None:
    q = (
        "A 12-tooth gear rotates clockwise at 60 rpm and drives a 24-tooth gear. "
        "The driven gear rotates {}. Animate the gears."
    )
    assert problem_fences([], q.format("counterclockwise"), [], True)
    assert not problem_fences([], q.format("clockwise"), [], True)


def test_a_gear_between_the_two_is_no_single_mesh() -> None:
    q = "A 12-tooth gear rotates clockwise at 60 rpm and drives a 24-tooth gear{}. Animate the gears."
    assert problem_fences([], q.format(""), [], True)
    assert not problem_fences([], q.format(" through an intermediate gear"), [], True)


def test_a_diagram_of_the_gears_is_the_gears() -> None:
    base = "A 12-tooth gear rotates clockwise at 60 rpm and drives a 24-tooth gear. "
    assert problem_fences([], base + "Draw a diagram of the gears.", [], True)
    assert not problem_fences([], base + "Draw a diagram of the forces on the gears.", [], True)


@pytest.mark.parametrize(
    ("question", "drawn"),
    [
        (
            "A 12-tooth gear rotates clockwise at 60 rpm and drives a 24-tooth gear without slipping. Animate the gears.",
            True,
        ),
        (
            "A 12-tooth gear rotates clockwise at 60 rpm and drives a 24-tooth gear that slips. Animate the gears.",
            False,
        ),
    ],
)
def test_gears_without_slipping_are_drawn(question: str, drawn: bool) -> None:
    from app.modules.physics.scene_drawing.figure_read import problem_fences

    assert bool(problem_fences([], question, [], True)) is drawn
