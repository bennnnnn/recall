"""Exercise the same model descriptions and solver outputs as the chat drawings."""

import json
import math

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.scene_drawing.build import physics_fences
from app.modules.physics.scene_drawing.forces import described_forces
from app.modules.physics.scene_drawing.vectors import described_vectors
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.solver import solve_physics


@pytest.mark.parametrize(
    ("text", "friction", "normal"),
    [
        (
            "A 5 kg block slides from rest down a smooth 30° incline. Use g=10 m/s². "
            "Find acceleration and normal force. Animate it and label the forces on the block.",
            False,
            "N = 43.30 N",
        ),
        (
            "A 4 kg block slides down a 25° ramp. The coefficient of kinetic friction "
            "is 0.2. Find its acceleration.",
            True,
            "N = 35.56 N",
        ),
    ],
)
def test_force_diagram_reuses_the_checked_slide(text: str, friction: bool, normal: str) -> None:
    forces = ["weight", "normal"] + (["friction"] if friction else [])
    description = json.dumps({"kind": "forces", "body": "block", "forces": forces})
    (scene,) = described_forces(description, [text])
    path = scene.bodies[0].path
    assert path[-1][0] > path[0][0] and path[-1][1] < path[0][1]
    assert scene.arrow_labels["normal"] == normal
    if friction:
        assert scene.arrow_labels["friction"] == "f = 7.11 N"
    else:
        assert scene.arrow_labels["gravity"] == "mg = 50 N"


def test_bob_has_a_length_measure_and_tension_toward_its_pivot() -> None:
    reading = extract_physics_intent("What is the period of an 80 cm simple pendulum?")
    assert reading is not None
    (scene,) = solve_physics(reading).simulation_specs
    (string,) = scene.tethers
    assert scene.centre == string.anchor
    assert scene.arrow_labels["centripetal"] == "T"
    (length,) = scene.vectors
    assert length.role == "measure" and length.label == "L = 0.8 m"
    assert math.hypot(length.dx, length.dy) == pytest.approx(0.8)
    assert length.anchor[0] < min(p[0] for p in scene.bodies[0].path)


def test_illustration_does_not_claim_a_measured_length() -> None:
    body = json.dumps({"kind": "illustration", "of": "pendulum"})
    (fence,) = physics_fences([body], ["Show me a pendulum swinging."])
    spec = json.loads(fence.splitlines()[1])
    assert spec["type"] == "pendulum" and not spec.get("vectors")


_CART = (
    "A 20 N force pulls a 2 kg cart at 60° above the horizontal along a smooth level "
    "track for 4 m from rest. Calculate work done and final speed. "
    "Animate the cart and label the force angle and displacement."
)


def _cart(text: str) -> SimulationBlockSpec:
    arrow = {
        "size": "20 N",
        "name": "cart",
        "mass": "2 kg",
        "direction": "60° above the horizontal",
    }
    body = {"kind": "vectors", "layout": "bodies", "quantity": "force", "arrows": [arrow]}
    (scene,) = described_vectors(json.dumps(body), [text])
    return scene


def test_work_displacement_and_force_are_in_the_same_frame() -> None:
    scene = _cart(_CART)
    (cart,) = scene.bodies
    assert cart.path[0] == [0, 0]
    assert cart.path[len(cart.path) // 2] == [1, 0]
    assert cart.path[-1] == [4, 0]
    distance, force = scene.vectors
    assert distance.role == "measure" and distance.dx == 4 and distance.body is None
    assert force.body == 0 and force.label == "20 N ∠60°"
    assert force.dx * distance.dx == pytest.approx(40)
    assert force.dy == pytest.approx(10 * math.sqrt(3))


@pytest.mark.parametrize(
    "text",
    [
        _CART.replace("smooth", "rough"),
        _CART.replace("level", "inclined"),
        _CART.replace("from rest", "at constant speed"),
        _CART.split("Animate")[0],
        _CART + " The cart is attached to a stretched spring.",
        _CART + " The cart pulls a hanging load over a pulley.",
        _CART + " The acceleration is 3 m/s².",
    ],
)
def test_unsupported_trajectories_leave_the_checked_force_static(text: str) -> None:
    scene = _cart(text)
    assert scene.type == "free_body"
    assert scene.bodies[0].path[0] == scene.bodies[0].path[-1]


@pytest.mark.parametrize("layout", ["chain", "tail"])
def test_one_force_has_the_same_motion_without_a_body_description(layout: str) -> None:
    arrow = {"size": "20 N", "direction": "60° above the horizontal"}
    body = {"kind": "vectors", "layout": layout, "quantity": "force", "arrows": [arrow]}
    assert described_vectors(json.dumps(body), [_CART]) == [_cart(_CART)]


def test_work_track_allows_a_stated_gravity() -> None:
    assert _cart(_CART + " Use g=10 m/s².") == _cart(_CART)


def test_equilibrium_acceleration_shows_actual_static_friction() -> None:
    question = (
        "A 3 kg block rests on a 15° incline with coefficient of static friction 0.5. "
        "Find its acceleration. Draw the forces."
    )
    reading = extract_physics_intent(question)
    assert reading is not None
    (scene,) = solve_physics(reading).simulation_specs
    assert scene.arrow_labels["friction"] == "f = 7.62 N"
    assert scene.bodies[0].path[0] == scene.bodies[0].path[-1]


def test_checked_motion_when_model_omits_the_drawing() -> None:
    from app.modules.physics.scene_drawing.figure_read import problem_fences

    (fence,) = problem_fences([], _CART, [], True)
    from app.modules.physics.fence import scene_fence

    assert fence == scene_fence(_cart(_CART).model_dump(mode="json", exclude_none=True))
    assert not problem_fences([], _CART, [], False)
    assert not problem_fences([], _CART, ["The floor is rough."], True)
    assert not problem_fences([], _CART.replace("2 kg", "1 kg"), [], True)
    assert not problem_fences([], _CART.replace("level track", "incline"), [], True)


@pytest.mark.parametrize(("angle", "held"), [(15, True), (45, False)])
def test_static_friction_never_becomes_a_kinetic_force(angle: int, held: bool) -> None:
    from app.modules.physics.scene_drawing.figure_read import problem_fences

    text = (
        f"A 3 kg block sits on a {angle}° slope. The coefficient of static friction is 0.5. "
        "Will it slide? Draw the forces and animate what happens."
    )
    (fence,) = problem_fences([], text, [], True)
    scene = SimulationBlockSpec.model_validate_json(fence.splitlines()[1])
    path = scene.bodies[0].path
    assert (path[0] == path[-1]) is held
    if held:
        assert scene.arrow_labels["friction"] == "f = 7.62 N"
    else:
        assert scene.arrow_labels["friction"] == "f"
        assert scene.alt and "m/s" not in scene.alt
