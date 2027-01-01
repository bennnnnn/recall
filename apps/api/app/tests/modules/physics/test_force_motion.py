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
    # "T" is the period in the working beside the picture.
    assert scene.arrow_labels["centripetal"] == "tension"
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
        _CART + " Air resistance is significant.",
        _CART.replace(
            "Calculate work done and final speed.",
            "An attached cable exerts an opposing tension. Calculate work done by the applied force.",
        ),
        _CART + " The motor also provides thrust.",
        _CART + " Drag cannot be neglected.",
        _CART + " The cart pulls a hanging load over a pulley.",
        _CART + " The acceleration is 3 m/s².",
        _CART.replace("A 20 N force", "A varying force averaging 20 N"),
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


def test_ignored_resistance_does_not_cancel_a_track() -> None:
    assert _cart(_CART + " Ignore air resistance.") == _cart(_CART)


@pytest.mark.parametrize("span", ["6 m", "3 s"])
@pytest.mark.parametrize(
    "other",
    [
        "Air resistance acts.",
        "A spring pulls back.",
        "An attached cable exerts an opposing tension.",
        "An auxiliary engine supplies thrust.",
    ],
)
def test_applied_force_alone_does_not_verify_a_speed(span: str, other: str) -> None:
    setup = f"A 12 N force pulls a 3 kg cart from rest {span} along a smooth level track. "
    ask = " Find its final speed."
    assert extract_physics_intent(setup + ask) is not None
    assert extract_physics_intent(setup + other + ask) is None
    net = setup.replace("12 N force", "12 N net force")
    assert extract_physics_intent(net + other + ask) is not None


@pytest.mark.parametrize(
    ("condition", "explain"),
    [
        ("Air resistance acts.", True),
        ("A spring pulls back.", True),
        ("Ignore drag.", False),
        ("An attached line applies tension.", True),
        ("The second motor supplies thrust.", True),
        ("Ignore tension.", False),
    ],
)
def test_work_remains_verified_even_when_motion_is_not_known(condition: str, explain: bool) -> None:
    from app.core.config import get_settings
    from app.modules.physics.prompt import solve_physics_request

    question = (
        "A 12 N force pulls a 3 kg cart from rest 6 m along a smooth level track. "
        f"{condition} Calculate work done by the applied force."
    )
    for animate in (True, False):
        _, block = solve_physics_request(
            question + (" Animate the cart." if animate else ""), get_settings(), True
        )
        assert block and block.canonical_answer == "72 J"
        if explain and animate:
            assert block.diagram_note and "net force" in block.diagram_note["en"]
        else:
            assert not block.diagram_note


@pytest.mark.parametrize(
    "target",
    [
        "stationary cart of mass 4 kg",
        "stationary object with a mass of 4 kg",
        "stationary ball whose mass is 4 kg",
        "body at rest of mass 4 kg",
    ],
)
def test_mass_owns_the_state_of_its_body(target: str) -> None:
    def collision(body: str) -> str:
        return (
            f"A cart of mass 2 kg moving right at 6 m/s collides with a {body}. "
            "They stick together. What is their velocity after impact? Animate the collision."
        )

    standard = extract_physics_intent(collision("stationary 4 kg cart"))
    stated = extract_physics_intent(collision(target))
    assert stated and standard and stated.physics_params == standard.physics_params
    (scene,) = solve_physics(stated).simulation_specs
    first, second = scene.bodies
    mid = len(first.path) // 2
    assert first.path[0][0] < first.path[mid][0]
    assert second.path[0] == second.path[mid]
    for body in scene.bodies:
        assert body.path[-1][0] - body.path[mid][0] == pytest.approx(
            (first.path[mid][0] - first.path[0][0]) / 3, abs=0.001
        )
    assert extract_physics_intent(collision(target + " moving at 2 m/s")) is None


def test_a_resting_first_body_keeps_its_state_across_the_contact_verb() -> None:
    reading = extract_physics_intent(
        "A 2 kg cart at rest is hit by a cart of mass 4 kg moving at 3 m/s. "
        "They stick together. What is their velocity?"
    )
    assert reading and reading.physics_params
    assert reading.physics_params["v1"] == 0 and reading.physics_params["v2"] == 3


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


@pytest.mark.parametrize("name", ["thrust force", "tension force", "thrust-force"])
def test_a_compound_force_name_is_one_interaction(name: str) -> None:
    setup = f"A 12 N {name} pulls a 3 kg cart from rest for 3 s along a smooth level track. "
    ask = "Find its final speed."
    assert extract_physics_intent(setup + ask) is not None
    assert extract_physics_intent(setup + "An auxiliary engine supplies thrust. " + ask) is None


@pytest.mark.parametrize(
    "later",
    [
        "The force acts for 3 s. Find its final speed.",
        "How fast is it going when this force stops after 3 s?",
    ],
)
def test_a_later_mention_of_the_measured_force_is_the_same_force(later: str) -> None:
    from app.modules.physics.net_force import others_share_the_force

    setup = "A 12 N force pulls a 3 kg cart from rest along a smooth level track. "
    assert not others_share_the_force((setup + later).lower())
    assert others_share_the_force((setup + "The force of the wind slows it. " + later).lower())


def test_a_force_description_keeps_its_picture_beside_the_checked_run() -> None:
    forces = ["weight", "normal", "tension"]
    description = json.dumps({"kind": "forces", "body": "cart", "forces": forces})
    question = (
        "A 12 N force pulls a 3 kg cart 6 m from rest along a smooth level surface. "
        "Calculate work done. Animate the cart."
    )
    motion, still = described_forces(description, [question])
    assert motion.bodies[0].path[-1] == [6, 0]
    assert still.type == "free_body"
    assert described_forces(description, [question.split("Animate")[0]]) == [still]


@pytest.mark.parametrize(
    "question",
    [
        "A 12 N force pulls a 3 kg cart from rest 6 m along a level track. "
        "Neglect friction and air resistance. Find its final speed.",
        "A 12 N force pulls a 3 kg cart from rest 6 m along a level track. "
        "Ignore friction, air resistance and the mass of the rope. Find its final speed.",
        "A 12 N force pulls a 3 kg cart from rest along a smooth level track. "
        "The applied force acts for 3 s. Find its final speed.",
        "A 3 kg cart is pushed from rest by a horizontal force. If the force is 12 N and acts "
        "for 4 s, find its final speed.",
        "Workers drag a 20 kg crate from rest with a force of 100 N for 3 s across a smooth "
        "floor. How fast is it moving?",
    ],
)
def test_the_one_force_said_again_keeps_its_answer(question: str) -> None:
    assert extract_physics_intent(question) is not None


@pytest.mark.parametrize(
    "other",
    [
        "Another force acts on it.",
        "A resistive force slows it.",
        "Do not neglect friction.",
        "Ignoring the wind, air resistance slows it.",
        "Drag slows the cart.",
        "It moves while friction acts.",
    ],
)
def test_a_force_clearly_beside_it_still_declines(other: str) -> None:
    from app.modules.physics.net_force import others_share_the_force

    setup = "A 12 N force pulls a 3 kg cart from rest 6 m along a level track. "
    assert others_share_the_force((setup + other).lower())


_FROM_REST = "A 12 N force pulls a 3 kg cart from rest for 3 s along a level track. "


@pytest.mark.parametrize(
    ("question", "shared"),
    [
        (_FROM_REST + "Find its final speed if friction acts.", True),
        (_FROM_REST + "Find its final speed if friction is negligible.", False),
        (_FROM_REST + "Find its final speed if there is no friction.", False),
        (_FROM_REST + "Frictional forces can be ignored. Find its final speed.", False),
        (_FROM_REST + "Ignore frictional forces. Find its final speed.", False),
        (_FROM_REST + "Frictional forces cannot be ignored. Find its final speed.", True),
        (_FROM_REST + "A frictional force acts. Find its final speed.", True),
        (_FROM_REST + "Find its speed. How would air resistance change the answer?", False),
        (_FROM_REST + "Find its speed. How would friction affect it?", False),
        ("A 12 N force pulls a 3 kg cart along a smooth track against an opposing force.", True),
        ("A 12 N force pulls a 3 kg cart against a 5 N opposing force.", False),
        ("A 12 N force pulls a 3 kg cart against an opposing force of 5 N.", False),
        ("A 12 N force from the engine is the only force on a 3 kg cart.", False),
        ("The force of the wind on the 3 kg sail cart is 12 N.", False),
    ],
)
def test_a_force_said_in_the_ask_or_beside_a_size_is_another(question: str, shared: bool) -> None:
    from app.modules.physics.net_force import others_share_the_force

    assert others_share_the_force(question.lower()) is shared


def test_a_worked_out_length_is_labelled_as_its_card_writes_it() -> None:
    reading = extract_physics_intent("What length pendulum has a period of 2 s?")
    assert reading is not None
    solved = solve_physics(reading)
    (scene,) = solved.simulation_specs
    assert solved.answer_value == "0.99 m"
    assert scene.vectors[0].label == "L = 0.99 m" and (scene.alt or "").startswith("A 0.99 m ")


@pytest.mark.parametrize(
    ("ask", "parts"),
    [
        (
            "Draw the free-body diagram with the weight resolved along and perpendicular to "
            "the slope.",
            ["mg sin 15° = 7.62 N", "mg cos 15° = 28.43 N"],
        ),
        ("Draw the free-body diagram.", []),
    ],
)
def test_a_solved_slope_shows_the_weight_components_it_is_asked_for(
    ask: str, parts: list[str]
) -> None:
    from app.core.config import get_settings
    from app.modules.physics.prompt import solve_physics_request

    slope = "A 3 kg block sits on a 15° slope with coefficient of static friction 0.5. "
    _, block = solve_physics_request(slope + "Will it slide? " + ask, get_settings(), True)
    assert block is not None
    (scene,) = [fence for fence in block.canonical_fences if fence["type"] == "incline"]
    assert [vector["label"] for vector in scene["vectors"]] == parts
