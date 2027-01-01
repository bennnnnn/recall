"""Asked pictures survive absent or unusable model descriptions only for closed setups."""

import json
import math
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.physics.scene_drawing import figure_read
from app.modules.physics.scene_drawing.figure_read import draw_physics_figure, problem_fences
from app.modules.physics.scene_drawing.known_setup import stated_scene

WORK = "A force of 40 N pulls a crate 6 m horizontally at 60 degrees to the direction of displacement. Find work done by the force. Show a labeled diagram."
FALL = "A 2 kg ball falls from rest through 5 m. Take g=10 m/s². Find its kinetic energy just before impact. Animate the energy transfer."
LOAD = "A 12 V battery powers a 4 Ω resistor. Find current and power, then animate conventional current around the circuit."


@pytest.mark.parametrize(
    ("query", "kind"), [(WORK, "vector_sum"), (FALL, "projectile_motion"), (LOAD, "circuit")]
)
async def test_missing_read_still_draws_an_explicit_setup(query: str, kind: str) -> None:
    with patch.object(
        figure_read,
        "read_physics_picture",
        new=AsyncMock(return_value=[]),
    ):
        drawn = await draw_physics_figure(
            query, [], Settings(figure_read_enabled=True, stem_solve_timeout_seconds=5)
        )
    assert drawn
    assert json.loads(drawn.splitlines()[1])["type"] == kind
    assert not problem_fences([], query, [], False)
    assert not problem_fences([], query, ["Use a different setup"], True)


@pytest.mark.parametrize("angle", [30, 60, 120])
def test_work_draws_the_angle_between_two_quantities(angle: int) -> None:
    scene = stated_scene(WORK.replace("60", str(angle)))
    assert scene
    distance, force = scene.vectors
    assert distance.label == "d = 6 m" and force.label == "F = 40 N"
    assert force.dx == pytest.approx(math.cos(math.radians(angle)))
    assert force.dy == pytest.approx(math.sin(math.radians(angle)))
    assert scene.angles[0].end_deg == pytest.approx(angle)
    assert not scene.ground and not scene.bodies


def test_combined_solve_and_drawing_uses_the_same_setup() -> None:
    scene = stated_scene(
        "A 25 N force acts at 120 degrees to a 4 m displacement. Calculate work and draw a diagram."
    )
    assert scene and scene.vectors[1].dx == pytest.approx(-0.5)


def test_fall_uses_the_stated_gravity_and_mass() -> None:
    scene = stated_scene(FALL.replace("10 m/s²", "8 m/s²"))
    assert scene and scene.alt and "80 J" in scene.alt
    body = scene.bodies[0]
    assert body.label == "2 kg"
    assert body.path[0][1] - body.path[-1][1] == pytest.approx(5)


def test_load_keeps_the_actual_resistance_and_source() -> None:
    scene = stated_scene(LOAD)
    assert scene and scene.circuit
    assert scene.circuit.source.label == "12 V"
    assert scene.circuit.load.label == "R = 4 Ω"
    assert scene.circuit.current == "I = 3 A"


@pytest.mark.parametrize(
    "query",
    [
        FALL.replace("from rest", "with air resistance from rest"),
        FALL.replace("through 5 m", "through 5 m and then 2 m"),
        FALL.replace("through 5 m", "next to a 5 m pole"),
        FALL.replace("from rest", "at 4 m/s"),
        LOAD.replace("resistor", "resistor and a lamp"),
        LOAD.replace("resistor", "resistor and a 6 Ω resistor"),
        LOAD + " What if the voltage doubled?",
        WORK.replace("at 60 degrees", "at 60 degrees or 45 degrees"),
        WORK.replace("40 N", "40 N or 30 N"),
    ],
)
def test_incomplete_or_extra_data_has_no_fallback(query: str) -> None:
    assert stated_scene(query) is None


@pytest.mark.parametrize(
    "setup",
    [
        "On Jupiter, a 2 kg ball is dropped from 5 m.",
        "On a distant planet a 2 kg ball falls from rest through 5 m.",
        "A 2 kg pendulum bob is released from rest from a height of 0.5 m above its lowest point.",
        "A 2 kg mass attached to a spring is released from a height of 1 m.",
        "A 2 kg block on a track is released from rest from a height of 5 m.",
        "A charged 2 kg ball is dropped from 5 m while an upward electric force acts on it.",
        "A 2 kg ball is dropped from 5 m in an electric field.",
        "Two balls, each of mass 2 kg, are dropped from 5 m.",
    ],
)
def test_height_alone_does_not_determine_a_drop(setup: str) -> None:
    assert not problem_fences([], setup + " Animate its motion.", [], True)


@pytest.mark.parametrize(
    ("setting", "energy"), [("On Jupiter, g=24 m/s².", 240), ("On the Moon,", 16.2)]
)
def test_release_respects_a_known_or_stated_gravity(setting: str, energy: float) -> None:
    scene = stated_scene(f"{setting} A 2 kg ball is dropped from 5 m. Animate its fall.")
    assert scene and scene.alt and str(energy) in scene.alt


@pytest.mark.parametrize(("when", "duration"), [("the first second", 1), ("the first 2 s", 2)])
def test_closed_release_stops_at_requested_window(when: str, duration: int) -> None:
    question = f"A 2 kg ball is dropped from 50 m. Use g=10 m/s². Animate its motion during {when}."
    scene = stated_scene(question)
    assert scene
    body = scene.bodies[0]
    assert body.path[-1][1] - body.radius == pytest.approx(50 - 5 * duration**2)
    assert scene.alt and f"{100 * duration**2:g} J" in scene.alt


def test_unknown_body_accepts_only_a_stated_acceleration() -> None:
    from app.modules.physics.release import is_vertical_release

    text = "On planet X, a rock is dropped from rest and accelerates at 4 m/s² for 3 s. How far does it fall?"
    assert is_vertical_release(text, (4,))
    assert not is_vertical_release(text, (5,))
    assert not is_vertical_release("On planet X, a rock is dropped from rest for 3 s.", (9.81,))


def test_naming_gravity_keeps_the_drop() -> None:
    text = "A 2 kg ball is dropped from 5 m. The force of gravity pulls it down. Animate its fall."
    assert stated_scene(text)


def test_a_circle_asked_for_its_first_second_draws_no_whole_lap() -> None:
    lap = (
        "A 0.5 kg mass moves in a circle of radius 2 m at 4 m/s. Find centripetal acceleration "
        "and force. Animate its motion"
    )
    assert problem_fences([], lap + ".", [], True)
    assert not problem_fences([], lap + " during the first second.", [], True)


@pytest.mark.parametrize(
    "question",
    [
        "A charged 2 kg ball is dropped from 5 m. Animate its fall in an electric field.",
        "A 2 kg ball is dropped from 5 m. Animate its fall with air resistance acting on it.",
        "A 2 kg ball is dropped from 1000 km above Earth's surface. Animate its fall.",
    ],
)
def test_a_drop_g_alone_does_not_govern_is_not_drawn(question: str) -> None:
    assert stated_scene(question) is None


def test_force_arrows_asked_for_keep_the_drop() -> None:
    assert stated_scene("A 2 kg ball is dropped from 5 m. Animate its fall and show the forces.")
