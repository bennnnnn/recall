"""Requested diagrams at the chat boundary, with no usable model drawing."""

import json

import pytest

from app.core.config import Settings
from app.modules.physics.prompt import solve_physics_request
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.schemas import SimulationBlockSpec


def _scene(q: str) -> SimulationBlockSpec:
    (fence,) = problem_fences([], q, [], True)
    assert not problem_fences([], q, [], False)
    assert not problem_fences([], q, ["A prior setup."], True)
    return SimulationBlockSpec.model_validate_json(fence.splitlines()[1])


_THROW = "A ball is thrown vertically upward at 30 m/s from ground level. Use g = 10 m/s². Find maximum height and time of flight. Animate the ball."
_SPRING = "A 0.5 kg mass on a spring of stiffness 200 N/m is released from rest 5 cm to the right of equilibrium. Find the period and maximum speed. Animate it."
_ELASTIC = "A spring extends by 4 cm for a force of 12 N within the elastic limit. Find its spring constant and stored energy. Plot force against extension."
_WHEEL = "A wheel of radius 0.50 m turns clockwise at 120 rpm. Calculate the rim speed and centripetal acceleration. Animate a point on the rim."
_ORBIT = "A satellite travels in a circular orbit of radius 7.0 × 10^6 m. Take GM = 3.92 × 10^14 m³/s². Find speed and period. Draw the orbit."
_FLOAT = "A uniform wooden cube of side 10 cm and density 650 kg/m³ floats in water of density 1000 kg/m³. What height sticks out? Sketch the waterline."


def test_complete_motion_uses_one_setup_across_asks() -> None:
    path = _scene(_THROW).bodies[0].path
    assert path[0] == path[-1]
    assert max(y for x, y in path) - path[0][1] == pytest.approx(45, rel=0.001)
    spring = _scene(_SPRING)
    assert spring.type == "spring" and spring.anchor
    assert max(x for x, y in spring.bodies[0].path) == pytest.approx(0.05)
    assert min(x for x, y in spring.bodies[0].path) == pytest.approx(-0.05, rel=0.001)


@pytest.mark.parametrize(
    "assumption", ["Ignore friction.", "Neglect drag.", "Damping is negligible."]
)
def test_absent_losses_leave_the_solved_path(assumption: str) -> None:
    assert _scene(_SPRING + " " + assumption).bodies == _scene(_SPRING).bodies


def test_constant_angular_speed_and_circular_orbit() -> None:
    wheel = _scene(_WHEEL)
    assert wheel.type == "orbit" and wheel.bodies[0].path[1][1] < 0
    assert wheel.bodies[0].path[0] == [0.5, 0]
    assert "6.28" in wheel.arrow_labels["velocity"]
    assert _scene(_WHEEL.replace("120 rpm", "2 Hz")).arrow_labels == wheel.arrow_labels
    orbit = _scene(_ORBIT)
    assert orbit.bodies[0].path[0] == [7e6, 0]
    assert "7483" in orbit.arrow_labels["velocity"]


def test_elastic_line_and_stored_energy() -> None:
    (fence,) = problem_fences([], _ELASTIC, [], True)
    graph = json.loads(fence.splitlines()[1])
    assert graph["points"][::40] == [[0, 0], [0.04, 12]]
    assert graph["shade_to_zero"] and "0.24" in graph["title"]


def test_waterline_is_set_by_density_ratio() -> None:
    s = _scene(_FLOAT)
    assert s.solids[0].kind == "fluid"
    assert s.solids[0].rect[-1] == 0
    cube = s.bodies[0]
    assert (cube.path[0][1] + cube.radius) / (2 * cube.radius) == pytest.approx(0.35)
    assert s.title and "65%" in s.title


@pytest.mark.parametrize(
    "q",
    [
        _THROW.replace("ground level", "a balcony above the street"),
        _SPRING.replace("right", "left"),
        _SPRING.replace("spring", "damped spring"),
        _SPRING + " It collides with a wall after 0.1 s.",
        _ELASTIC.replace("within", "beyond"),
        _SPRING + " Do not ignore friction.",
        _SPRING + " Ignore friction. Air resistance acts.",
        _WHEEL + " Its angular speed is changing.",
        _WHEEL + " The wheel accelerates.",
        _WHEEL + " Its angular velocity decreases.",
        _WHEEL + " It starts from rest.",
        _WHEEL.replace("radius", "diameter"),
        _WHEEL.replace("wheel", "rolling wheel"),
        _ORBIT.replace("circular", "elliptical"),
        _FLOAT.replace("650", "1300"),
        _FLOAT.replace("cube", "sphere"),
        _FLOAT.replace("floats", "is held by a string"),
    ],
)
def test_not_enough_for_this_scene(q: str) -> None:
    assert not problem_fences([], q, [], True)


def test_quantity_requests_do_not_gate_a_complete_picture() -> None:
    assert _scene(_WHEEL.replace("centripetal acceleration", "acceleration")).type == "orbit"
    assert _scene(_SPRING.replace("period", "frequency")).bodies == _scene(_SPRING).bodies
    graph_only = _ELASTIC.replace("Find its spring constant and stored energy. ", "")
    assert problem_fences([], graph_only, [], True) == problem_fences([], _ELASTIC, [], True)
    assert not problem_fences([], _WHEEL + " It has angular acceleration.", [], True)


def test_hanging_release_starts_on_the_stated_side() -> None:
    hanging = _SPRING.replace("on a", "hanging from a")
    for side, start in [("above", max), ("below", min)]:
        scene = _scene(hanging.replace("to the right of", side))
        ys = [y for _, y in scene.bodies[0].path]
        assert not scene.ground and ys[0] == start(ys)
        assert max(ys) - min(ys) == pytest.approx(0.1, rel=0.002)


_HUNG = (
    "A 0.5 kg mass hanging from a spring of stiffness 200 N/m is released from rest when the "
    "spring is stretched 5 cm beyond its natural length. "
)


def test_a_stretch_from_the_natural_length_is_not_the_hanging_swing() -> None:
    assert not problem_fences(
        [], f"{_HUNG}Find the period and maximum speed. Animate it.", [], True
    )
    assert (
        solve_physics_request(f"{_HUNG}Find the maximum speed.", Settings(), True)[0] != "verified"
    )
    level = f"{_HUNG}Find the maximum speed.".replace("hanging from", "on a table held by")
    assert solve_physics_request(level, Settings(), True)[0] == "verified"


def test_a_small_swing_keeps_the_spring_outside_the_mass() -> None:
    scene = _scene(_SPRING.replace("5 cm", "5 mm"))
    body = scene.bodies[0]
    assert scene.anchor and min(x for x, _ in body.path) - body.radius > scene.anchor[0]


@pytest.mark.parametrize(
    "q",
    [
        _WHEEL + " The wheel reverses direction.",
        _SPRING.replace(
            "is released from rest 5 cm to the right of equilibrium",
            "oscillates with amplitude 5 cm and passes through equilibrium moving right at the start",
        ),
        _ELASTIC.replace("Plot force", "Plot signed restoring-force"),
        _FLOAT.replace("uniform wooden", "sealed hollow wooden"),
        _FLOAT.replace(
            "What height sticks out? Sketch the waterline",
            "The cube is pushed fully underwater and released from rest. Animate it",
        ),
    ],
)
def test_another_start_body_or_force_is_not_drawn(q: str) -> None:
    assert not problem_fences([], q, [], True)


@pytest.mark.parametrize(
    "question",
    [
        _SPRING.replace("to the right of", "below"),
        _WHEEL + " The point starts at the top of the wheel.",
        _ELASTIC.replace("A spring", "A non-linear spring"),
    ],
)
def test_a_setup_the_replay_does_not_hold_is_not_drawn(question: str) -> None:
    from app.modules.physics.scene_drawing.figure_read import problem_fences

    assert problem_fences([], question, [], True) == []
