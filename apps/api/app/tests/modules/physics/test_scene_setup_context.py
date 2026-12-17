"""The drawn setup comes from the question, including the units and the time it gives."""

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.scene_drawing.values import Stated
from app.modules.physics.solver import solve_physics


@pytest.mark.parametrize(("radius", "metres"), [("30cm", 0.15), ("2 m", 1)])
def test_concave_focus_in_the_asked_unit(radius: str, metres: float) -> None:
    intent = extract_physics_intent(
        f"The radius of curvature of a concave mirror is {radius}. What is the focal length?"
    )
    assert intent is not None
    (scene,) = solve_physics(intent).simulation_specs
    assert scene.optics and scene.optics.focal == pytest.approx(metres)
    assert scene.optics.object is None and scene.optics.image is None
    for ray in scene.optics.rays:
        hit, end = ray.points[-2:]
        assert hit[1] + (end[1] - hit[1]) * (-metres / end[0]) == pytest.approx(0)


def test_fall_distance_draws_the_requested_motion() -> None:
    intent = extract_physics_intent(
        "Using g = 10 m/s^2, how far does an object fall from rest in 3 s?"
    )
    assert intent is not None
    result = solve_physics(intent)
    assert not result.graph_specs
    (scene,) = result.simulation_specs
    path = scene.bodies[0].path
    assert path[0][1] - path[-1][1] == pytest.approx(45)
    assert not scene.ground


@pytest.mark.parametrize(
    ("description", "drawn"),
    [
        ("one metre long", True),
        ("two metres long", False),
        ("two point one metres long", False),
        ("one metre and a half long", False),
    ],
)
def test_scene_measures_the_whole_stated_length(description: str, drawn: bool) -> None:
    stated = Stated.of(f"Its string is {description}.")
    assert bool(stated.take("one metre", "m")) is drawn
