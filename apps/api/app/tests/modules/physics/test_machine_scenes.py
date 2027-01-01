"""Machine diagrams must preserve physical roles, distances and directions."""

import math

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.schemas import SimulationBlockSpec


def _scene(q: str) -> SimulationBlockSpec:
    (fence,) = problem_fences([], q, [], True)
    return SimulationBlockSpec.model_validate_json(fence.splitlines()[1])


@pytest.mark.parametrize(
    ("kind", "drive", "lift", "side"),
    [
        ("first-class", 80, 20, -1),
        ("class I", 80, 20, -1),
        ("class II", 80, 20, 1),
        ("III-class", 20, 80, 1),
        ("class 3", 20, 80, 1),
        ("class III", 20, 80, 1),
        ("class 2", 80, 20, 1),
        ("third class", 20, 80, 1),
    ],
)
def test_lever_class_fixes_sides(kind: str, drive: int, lift: int, side: int) -> None:
    q = (
        f"Draw a {kind} lever with a {lift} cm load arm and an effort arm of {drive} cm. "
        "The effort is 100 N and the load is 320 N."
    )
    s = _scene(q)
    assert s.type == "lever" and s.pivot == [0, 0]
    effort, load, arm, other = s.vectors
    assert effort.anchor == [side * drive / 100, 0] and effort.dy == side * 100
    assert load.anchor == [lift / 100, 0] and load.dy == -320
    assert arm.dx == effort.anchor[0] and other.dx == load.anchor[0]
    assert arm.role == other.role == "measure"


def test_unspecified_lever_is_an_example() -> None:
    q = (
        "A lever lifts a load of 360 N using an effort of 120 N. "
        "The load arm is 0.25 m and the effort arm is 1 m. Draw the lever."
    )
    scene = _scene(q)
    assert scene.title and "Example" in scene.title
    assert [v.label for v in scene.vectors] == ["Effort 120 N", "Load 360 N", "1 m", "0.25 m"]
    assert not problem_fences([], q, ["There is also a spring."], True)
    assert not problem_fences([], q, [], False)


@pytest.mark.parametrize(
    "q",
    [
        "A 600 N crate is pushed up a 5 m ramp rising 1 m. The effort is 150 N along the ramp.",
        "A ramp of height 100 cm is 5 m long. The effort is 150 N and the load is 0.6 kN.",
    ],
)
def test_slope_and_dimensions_follow_the_given_geometry(q: str) -> None:
    s = _scene(q + " Draw it.")
    assert s.type == "incline" and s.ground and s.incline_deg
    # Scene fences round each independent coordinate to six significant figures.
    angle = -math.radians(s.incline_deg)
    assert math.sin(angle) == pytest.approx(1 / 5, rel=3e-5)
    effort, load, length, rise = s.vectors
    assert math.hypot(effort.dx, effort.dy) == pytest.approx(150, rel=3e-5)
    assert effort.dy / effort.dx == pytest.approx(math.tan(angle), rel=3e-5)
    assert load.dy == -600 and load.dx == 0
    assert math.hypot(length.dx, length.dy) == pytest.approx(5, rel=3e-5)
    assert rise.dy == 1
    x, y = s.bodies[0].path[0]
    assert y * math.cos(angle) - x * math.sin(angle) == pytest.approx(s.bodies[0].radius, rel=3e-5)


@pytest.mark.parametrize(
    "setup",
    [
        "A class IV lever with effort arm 1 m and load arm 2 m",
        "A class I or class III lever with effort arm 1 m and load arm 2 m",
        "A 5 m ramp rising 1 m with a crate sliding down the slope",
        "A 5 m ramp rising 1 m with a crate pushed up and down",
        "A third-class lever with effort arm 2 m and load arm 1 m",
        "A lever with effort arm 1 m and effort arm 2 m",
        "A lever with effort arm 1 m and load arm 2 m and another arm of three metres",
        "A ramp of length 1 m and height 2 m",
        "A 5 m ramp rising 1 m with a second 150 N load",
        "A ramp with a length of 5 m and a width of 1 m",
        "A ramp of length 5 m and height 2 m with a horizontal pull",
    ],
)
def test_no_incomplete_or_conflicting_machine(setup: str) -> None:
    q = setup + ". The load is 400 N and the effort is 150 N. Draw the machine."
    assert not problem_fences([], q, [], True)


@pytest.mark.parametrize("action", ["pushed down", "pulled downhill along", "pushed down along"])
def test_force_along_negative_slope(action: str) -> None:
    q = f"A 600 N crate is {action} a 5 m ramp rising 1 m. The effort is 150 N along the ramp. Draw it."
    s = _scene(q)
    effort, load, length, rise = s.vectors
    assert effort.dx < 0 and effort.dy == pytest.approx(-30)
    assert load.dy == -600 and length.dx > 0 and rise.dy == 1
    assert s.alt and "down the ramp" in s.alt


@pytest.mark.parametrize(
    ("name", "forces", "effort", "load"),
    [
        ("first", "The effort is 100 N upward and the load is 320 N", 100, -320),
        ("second", "The load is 320 N upwards and the effort is 100 N down", -100, 320),
        ("first", "The load is 320 N down and the effort is 100 N upward", 100, -320),
    ],
)
def test_lever_force_directions_follow_the_measurements(
    name: str, forces: str, effort: int, load: int
) -> None:
    q = f"Draw a {name}-class lever with effort arm 0.8 m and load arm 0.2 m. {forces}."
    s = _scene(q)
    assert [v.dy for v in s.vectors[:2]] == [effort, load]


def test_ambiguous_direction_is_not_attached_to_a_lever_force() -> None:
    q = (
        "Draw a class II lever with effort arm 0.8 m and load arm 0.2 m. "
        "The effort is 100 N and the load is 320 N. One force points upward."
    )
    assert not problem_fences([], q, [], True)


@pytest.mark.asyncio
@pytest.mark.parametrize(("direction", "moment"), [("upward", -144), ("downward", 16)])
async def test_lever_drawing_context_uses_signed_moments(direction: str, moment: int) -> None:
    from app.core.config import Settings
    from app.modules.physics.prompt import build_physics_augmentation

    q = (
        "Draw a first-class lever with effort arm 0.8 m and load arm 0.2 m. "
        f"The effort is 100 N {direction} and the load is 320 N."
    )
    note, block, _, _ = await build_physics_augmentation(q, Settings(), needs_subject=True)
    assert block and block.canonical_fence and not block.allow_direct
    assert note and f"net moment {moment} N" in note
    assert not block.canonical_answer
    _, plain, _, _ = await build_physics_augmentation(q[7:], Settings(), needs_subject=True)
    assert plain is None


async def test_a_trailing_drawing_request_gets_the_signed_moments() -> None:
    from app.core.config import Settings
    from app.modules.physics.prompt import build_physics_augmentation

    q = (
        "A first-class lever has effort arm 0.8 m and load arm 0.2 m. "
        "The effort is 100 N upward and the load is 320 N. Draw it."
    )
    note, block, _, _ = await build_physics_augmentation(q, Settings(), needs_subject=True)
    assert block and block.canonical_fence and block.picture_only
    assert note and "net moment -144 N" in note


@pytest.mark.parametrize(
    "q",
    [
        "Draw a lever with effort arm 0.8 m and load arm 0.2 m. The effort is 100 N and the load "
        "is 320 N, both on the same side of the fulcrum.",
        "Draw all the forces on a first-class lever in equilibrium with effort arm 0.8 m and load "
        "arm 0.2 m. The effort is 80 N and the load is 320 N.",
        "Draw a force diagram of a first-class lever with effort arm 0.8 m and load arm 0.2 m. "
        "The effort is 80 N and the load is 320 N.",
    ],
)
def test_no_arrangement_or_force_the_question_did_not_get(q: str) -> None:
    assert not problem_fences([], q, [], True)


@pytest.mark.parametrize(
    ("question", "drawn"),
    [
        (
            "Draw a first-class lever with effort arm 0.8 m and load arm 0.2 m. The effort is 100 N and the lever's weight is 320 N.",
            False,
        ),
        (
            "Draw a first-class lever with effort arm 0.8 m and load arm 0.2 m. The effort is 100 N and the load is 320 N.",
            True,
        ),
        (
            "Draw a first-class lever with effort arm 0.8 m and load arm 0.2 m. The effort is 100 N and the weight is 320 N.",
            True,
        ),
    ],
)
def test_a_lever_with_its_own_weight_is_not_drawn(question: str, drawn: bool) -> None:
    from app.modules.physics.scene_drawing.figure_read import problem_fences

    assert bool(problem_fences([], question, [], True)) is drawn
