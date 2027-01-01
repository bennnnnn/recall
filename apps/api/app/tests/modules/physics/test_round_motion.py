"""Time, scale, bearings and both directions of the picture read."""

import json
import math

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.scene_drawing.known_setup import stated_scene
from app.modules.physics.solvers.circular import solve_circular

LAP = "A 0.5 kg mass moves in a circle of radius 2 m at 4 m/s. Find centripetal acceleration and force. Animate it and show the velocity and force vectors."
SPIN = "A wheel starts at rest and has constant angular acceleration 2 rad/s² for 5 s. Find angular speed and angular displacement. Animate the rotation."


@pytest.mark.parametrize(("sense", "sign"), [("", 1), ("clockwise", -1), ("counter-clockwise", 1)])
def test_one_lap_with_physical_vectors(sense: str, sign: int) -> None:
    query = LAP.replace("moves in", f"moves {sense} in")
    (fence,) = problem_fences([], query, [], True)
    spec = json.loads(fence.splitlines()[1])
    assert spec["type"] == "orbit"
    assert spec["arrow_labels"] == {"velocity": "v = 4 m/s", "centripetal": "F = 4 N"}
    path = spec["bodies"][0]["path"]
    assert path[1][1] * sign > 0
    assert path[0] == pytest.approx(path[-1])
    # Scene coordinates cross the wire at six significant figures.
    assert all(math.hypot(*point) == pytest.approx(2, rel=5e-6) for point in path)


def test_acceleration_without_mass_does_not_claim_force() -> None:
    query = (
        LAP.replace("0.5 kg ", "")
        .replace(" and force", "")
        .replace("force vectors", "acceleration vectors")
    )
    (fence,) = problem_fences([], query, [], True)
    assert json.loads(fence.splitlines()[1])["arrow_labels"]["centripetal"] == "a = 8 m/s²"


@pytest.mark.parametrize("elapsed", [1, 5, 8])
def test_angular_displacement_is_quadratic_in_playback_time(elapsed: int) -> None:
    query = SPIN.replace("5 s", f"{elapsed} s")
    (fence,) = problem_fences(["bad description"], query, [], True)
    scene = json.loads(fence.splitlines()[1])
    assert scene["tethers"][0]["anchor"] == [0, 0]
    path = scene["bodies"][0]["path"]
    assert len(path) <= 500
    for i, point in enumerate(path):
        angle = (elapsed * i / (len(path) - 1)) ** 2
        assert point == pytest.approx([math.cos(angle), math.sin(angle)], rel=5e-6)


@pytest.mark.parametrize(
    "query",
    [
        SPIN.replace("5 s", "300 s"),
        SPIN.replace("constant", "varying"),
        SPIN.replace("starts at rest and ", ""),
        SPIN + " Assume it has a radius of 3 m.",
        LAP.replace("a circle", "a vertical circle"),
        LAP.replace("radius", "diameter"),
        LAP.replace("4 m/s", "4 m/s or 5 m/s"),
        LAP.replace("moves", "moves clockwise then counterclockwise"),
        LAP + " Another body has mass 3 kg.",
    ],
)
def test_no_misleading_or_aliased_motion(query: str) -> None:
    assert not problem_fences([], query, [], True)


@pytest.mark.parametrize("query", [LAP, SPIN])
def test_no_picture_from_partial_context_or_without_request(query: str) -> None:
    assert not problem_fences([], query, ["What if it slows down?"], True)
    assert not problem_fences([], query, [], False)


@pytest.mark.parametrize(("sense", "sign"), [("clockwise", -1), ("counterclockwise", 1)])
@pytest.mark.parametrize(
    "target", ["centripetal force", "centripetal acceleration", "angular speed", "period"]
)
def test_solver_and_missing_read_agree_on_direction(sense: str, sign: int, target: str) -> None:
    query = f"A 2 kg ball moves {sense} in a circle of radius 3 m at 6 m/s. Find its {target}."
    intent = extract_physics_intent(query)
    assert intent
    (spec,) = solve_circular(intent).simulation_specs
    assert spec.bodies[0].path[1][1] * sign > 0
    (fence,) = problem_fences([], query + " Animate the motion.", [], True)
    path = json.loads(fence.splitlines()[1])["bodies"][0]["path"]
    assert path[1] == pytest.approx(spec.bodies[0].path[1], rel=5e-6)


def test_fractional_acceleration_with_a_duration() -> None:
    text = "A disc starts from rest with constant angular acceleration 1.5 rad/s² for 4 s. Find angular displacement. Animate this motion."
    (fence,) = problem_fences([], text, [], True)
    assert "12 rad" in json.loads(fence.splitlines()[1])["alt"]
    assert not problem_fences([], text.replace("for 4 s", "for 4 s then coasts for 3 s"), [], True)


@pytest.mark.parametrize(
    ("ask", "label"),
    [("centripetal acceleration", "a = 8 m/s²"), ("centripetal force", "F = 4 N")],
)
def test_the_inward_arrow_is_the_quantity_asked(ask: str, label: str) -> None:
    scene = stated_scene(
        f"A 0.5 kg mass moves in a circle of radius 2 m at 4 m/s. Find {ask}. "
        "Animate it and show the vectors."
    )
    assert scene is not None and label in json.dumps(scene.model_dump(), ensure_ascii=False)


def test_a_time_said_twice_is_one_time() -> None:
    from app.modules.physics.extract import extract_physics_intent

    wheel = "A wheel accelerates from rest at 3 rad/s^2 for 4 s. What is its angular velocity "
    intent = extract_physics_intent(wheel + "after 4 s?")
    assert intent is not None and (intent.physics_params or {}).get("t") == 4
    later = extract_physics_intent(wheel + "after 9 s?")
    assert later is None or (later.physics_params or {}).get("t") != 4
