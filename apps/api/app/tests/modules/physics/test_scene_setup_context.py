"""The drawn setup comes from the question, including the units and the time it gives."""

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.scene_drawing.values import Stated
from app.modules.physics.solver import solve_physics


@pytest.mark.parametrize(("radius", "focal", "label"), [("30cm", 15, "15 cm"), ("2 m", 1, "1 m")])
def test_concave_focus_in_the_asked_unit(radius: str, focal: float, label: str) -> None:
    intent = extract_physics_intent(
        f"The radius of curvature of a concave mirror is {radius}. What is the focal length?"
    )
    assert intent is not None
    (scene,) = solve_physics(intent).simulation_specs
    assert scene.optics and scene.optics.focal == pytest.approx(focal)
    assert label in scene.alt
    assert scene.optics.object is None and scene.optics.image is None
    for ray in scene.optics.rays:
        hit, end = ray.points[-2:]
        assert hit[1] + (end[1] - hit[1]) * (-focal / end[0]) == pytest.approx(0)


@pytest.mark.parametrize("motion", ["fall from rest", "released from rest fall"])
def test_fall_distance_draws_the_requested_motion(motion: str) -> None:
    intent = extract_physics_intent(f"Using g = 10 m/s^2, how far does an object {motion} in 3 s?")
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


@pytest.mark.parametrize(
    "question",
    [
        "A package is dropped from a plane flying horizontally at a height of 500 m.",
        "A skydiver with a parachute is dropped from a helicopter hovering 500 m above ground.",
        "A box is dropped from a moving train.",
        "A block falls from rest down an incline.",
        "A ball falls from rest with air resistance.",
    ],
)
def test_drop_guard_refuses_other_setups(question: str) -> None:
    from app.modules.physics.scene_drawing.guards import GUARDS

    assert GUARDS["free_fall"](Stated.of(question), {})


@pytest.mark.parametrize(
    ("suffix", "acceleration"),
    [(" Draw the graph.", 10), (" Plot it.", 10), ("", 5), (" With air resistance.", 10)],
)
def test_timed_drop_preserves_other_requests(suffix: str, acceleration: int) -> None:
    from app.modules.physics.request_context import with_request_context

    question = "Using g = 10 m/s^2, how far does an object fall from rest in 3 s?"
    intent = extract_physics_intent(question)
    assert intent and intent.scene_setup == "vertical_drop"
    params = {**(intent.physics_params or {}), "a": acceleration}
    original = intent.model_copy(update={"scene_setup": None, "physics_params": params})
    assert with_request_context(original, question + suffix).scene_setup is None


def test_convex_mirror_does_not_draw_a_real_focus() -> None:
    from app.modules.physics.request_context import with_request_context

    question = "The radius of curvature of a concave mirror is 30 cm. What is the focal length?"
    intent = extract_physics_intent(question)
    assert intent and intent.scene_setup == "concave_mirror"
    original = intent.model_copy(update={"scene_setup": None})
    assert with_request_context(original, question.replace("concave", "convex")).scene_setup is None
