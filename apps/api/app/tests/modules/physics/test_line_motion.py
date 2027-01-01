"""Bodies on one level line and bodies leaving one height together: the builders over a grid of
signed values, and the questions that ask to see them."""

from __future__ import annotations

import itertools

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.solvers.line_scenes import LineBody, line_scene
from app.modules.physics.solvers.motion_scenes import vertical_scene

_SETTINGS = Settings(math_tools_enabled=True)


def _sign(value: float, tolerance: float = 1e-9) -> int:
    return 0 if abs(value) <= tolerance else (1 if value > 0 else -1)


def _turns(xs: list[float]) -> int:
    moves = [move for a, b in itertools.pairwise(xs) if (move := _sign(b - a, 1e-9))]
    return sum(1 for a, b in itertools.pairwise(moves) if a != b)


# (u, a, halts, x0, t_end): constant speed either way, speeding up from rest or from a speed,
# slowing to a stop and staying, slowing and turning back, from either start.
_ONE_BODY = [
    (3.0, 0.0, False, 0.0, 4.0),
    (-3.0, 0.0, False, 5.0, 4.0),
    (0.0, 2.0, False, 0.0, 4.0),
    (0.0, -2.0, False, 10.0, 4.0),
    (2.0, 1.5, False, 0.0, 3.0),
    (-2.0, -1.5, False, 0.0, 3.0),
    (20.0, -4.0, True, 0.0, 8.0),
    (-20.0, 4.0, True, 0.0, 8.0),
    (20.0, -4.0, True, 0.0, 3.0),
    (6.0, -2.0, False, 0.0, 5.0),
    (-6.0, 2.0, False, 1.0, 5.0),
]


@pytest.mark.parametrize("u,a,halts,x0,t_end", _ONE_BODY)
def test_line_scene_walks_one_body_by_its_signed_values(
    u: float, a: float, halts: bool, x0: float, t_end: float
) -> None:
    scene = line_scene([LineBody(u, a, x0=x0, halts=halts)], t_end, alt="a body")
    assert scene is not None and scene.type == "collision"
    assert scene.title_key == "straight_line"
    (body,) = scene.bodies
    xs = [point[0] for point in body.path]
    assert all(point[1] == 0.0 for point in body.path)
    stops_at = -u / a if a and u * a < 0 else None
    halted = halts and stops_at is not None and stops_at < t_end
    t_last = stops_at if halted and stops_at is not None else t_end
    assert xs[0] == pytest.approx(x0)
    assert xs[-1] == pytest.approx(x0 + u * t_last + 0.5 * a * t_last**2, abs=1e-3)
    # It sets off the way u says; from rest, the way a pushes.
    assert _sign(xs[1] - xs[0], 1e-9) == (_sign(u) or _sign(a))
    # A body a force turns back turns once; a halted one stops and stays; the rest never turn.
    reverses = not halts and stops_at is not None and stops_at < t_end
    assert _turns(xs) == (1 if reverses else 0)
    if halted:
        assert xs[-1] == pytest.approx(xs[-2]) and xs[-1] == pytest.approx(max(xs, key=abs))


@pytest.mark.parametrize(
    "first,second,meets",
    [
        # A chase: the faster closes a 20 m gap in 10 s.
        (LineBody(4.0), LineBody(2.0, x0=20.0), 10.0),
        # Toward each other from 30 m apart: they meet at 5 s.
        (LineBody(4.0), LineBody(-2.0, x0=30.0), 5.0),
        # One from rest speeding up after one moving steadily ahead: 2 m/s and a = 1, 0 apart.
        (LineBody(0.0, 1.0), LineBody(2.0), 4.0),
    ],
)
def test_line_scene_two_bodies_meet_when_the_numbers_say(
    first: LineBody, second: LineBody, meets: float
) -> None:
    t_end = meets * 1.25
    scene = line_scene([first, second], t_end, alt="two bodies")
    assert scene is not None
    one, two = scene.bodies
    assert len(scene.bodies) == 2
    # Two lanes, side by side.
    assert one.path[0][1] != two.path[0][1]
    index = round(meets / t_end * (len(one.path) - 1))
    assert one.path[index][0] == pytest.approx(two.path[index][0], abs=1e-3)
    assert one.path[0][0] == pytest.approx(first.x0)
    assert two.path[0][0] == pytest.approx(second.x0)


def test_line_scene_draws_nothing_that_does_not_move() -> None:
    assert line_scene([LineBody(0.0)], 4.0, alt="still") is None
    assert line_scene([LineBody(3.0)], 0.0, alt="no time") is None
    assert line_scene([LineBody(1.0)] * 3, 4.0, alt="three") is None


@pytest.mark.parametrize(
    "beside",
    [((0.0, "1 kg"), (0.0, "3 kg")), ((0.0, None), (5.0, None))],
    ids=["two-drops", "drop-and-level-launch"],
)
def test_vertical_scene_two_bodies_fall_the_same(beside: tuple[tuple[float, str], ...]) -> None:
    scene = vertical_scene(20.0, 0.0, 9.8, (2 * 20.0 / 9.8) ** 0.5, ground=True, beside=beside)
    assert scene is not None
    assert len(scene.bodies) == 2
    first, second = (body.path for body in scene.bodies)
    assert [point[1] for point in first] == [point[1] for point in second]
    assert first[-1][1] == pytest.approx(scene.bodies[0].radius)
    for path, (speed, _) in zip((first, second), beside, strict=True):
        assert path[-1][0] - path[0][0] == pytest.approx(speed * (2 * 20.0 / 9.8) ** 0.5)
    assert [body.label for body in scene.bodies] == [label for _, label in beside]
    # Two balls never start as one, and a level launch beside the drop is a projectile.
    assert first[0] != second[0]
    launched = any(speed for speed, _ in beside)
    assert scene.title_key == ("projectile" if launched else "free_fall")


def _scenes(text: str) -> tuple[str | None, list[tuple[str, int]]]:
    intent = extract_physics_intent(text)
    block = None if intent is None else build_verified_physics_block(intent, _SETTINGS)
    if block is None:
        return None, []
    fences = [fence for fence in (block.canonical_fence, *block.canonical_fences) if fence]
    return block.canonical_answer, [
        (fence["type"], len(fence.get("bodies") or [])) for fence in fences if fence.get("bodies")
    ]


@pytest.mark.parametrize(
    "text,answer,scenes",
    [
        # QA turn 265, asked to animate: the cart speeding up from rest.
        (
            "A 3 kg cart starts from rest. A constant force of 6 N acts for 4 s. Animate the "
            "cart speeding up and tell me its final speed.",
            "8 m/s",
            [("collision", 1)],
        ),
        # Not asked to animate: the push picture, as before.
        (
            "A 3 kg cart starts from rest. A constant force of 6 N acts for 4 s. What is its "
            "final speed?",
            "8 m/s",
            [("free_body", 1)],
        ),
        # QA turn 271 (its time in digits): a glide at constant speed.
        (
            "A skater glides without friction at 3 m/s on level ice. Animate the first 4 s and "
            "show how far she goes.",
            "12 m",
            [("collision", 1)],
        ),
        (
            "A skater glides without friction at 3 m/s on level ice. How far does she go in 4 s?",
            "12 m",
            [],
        ),
        # A braked car slowing to a stop.
        (
            "A car moving at 20 m/s brakes at 4 m/s² for 3 s. How far does it go? Animate it.",
            "42 m",
            [("collision", 1)],
        ),
        # A chase, both runners on the track.
        (
            "A runner at 4 m/s chases a jogger at 2 m/s who is 20 m ahead. Animate the chase. "
            "How long until the runner catches up?",
            "10 s",
            [("collision", 2)],
        ),
        (
            "A runner at 4 m/s chases a jogger at 2 m/s who is 20 m ahead. How long until the "
            "runner catches up?",
            "10 s",
            [],
        ),
        # Two bodies leaving one height together.
        (
            "A 1 kg ball and a 3 kg ball are dropped together from 5 m in a vacuum. How long "
            "does each take to land? Use g = 10 m/s².",
            "1 s",
            [("projectile_motion", 2)],
        ),
        (
            "Two balls start 20 m above the ground. One is dropped and the other is thrown "
            "horizontally at 5 m/s at the same time. How long does each take to land?",
            "2.02 s",
            [("projectile_motion", 2)],
        ),
        # Up and down is no level line (review of #3109): a drop at g falls, in the existing
        # vertical scene (#3106); a lift keeps its graph alone.
        (
            "A stone is dropped from rest. Taking a = 9.8 m/s², how far does it fall in 3 s? "
            "Animate it.",
            "44.10 m",
            [("projectile_motion", 1)],
        ),
        (
            "A lift accelerates upward from rest at 2 m/s² for 3 s. How far does it rise? "
            "Animate it.",
            "9 m",
            [],
        ),
        # "In motion" describes the body; it asks to see nothing.
        ("An object in motion at 3 m/s travels for 4 s. How far does it go?", "12 m", []),
        # Masses as the givens reader folds them.
        (
            "A 1.5 × 10^3 kg car and a 2.0 × 10^3 kg truck are dropped together from 20 m. How "
            "long does each take to land?",
            "2.02 s",
            [("projectile_motion", 2)],
        ),
        # Joined together, one body.
        (
            "A 2 kg block and a 3 kg block glued together are dropped from 5 m. How long does it "
            "take to land?",
            "1.01 s",
            [("projectile_motion", 1)],
        ),
        # Look-alikes: one body, as before.
        (
            "A 2 kg ball is dropped from 5 m. How long does it take to land?",
            "1.01 s",
            [("projectile_motion", 1)],
        ),
        (
            "A 2 kg ball is dropped from 5 m while a 3 kg box sits on the floor. How long does "
            "the ball take to land?",
            "1.01 s",
            [("projectile_motion", 1)],
        ),
        (
            "A ball is thrown horizontally at 5 m/s from a 20 m cliff. How long until it lands?",
            "2.02 s",
            [("projectile_motion", 1)],
        ),
    ],
)
def test_questions_draw_the_motion_they_describe(
    text: str, answer: str, scenes: list[tuple[str, int]]
) -> None:
    assert _scenes(text) == (answer, scenes)


@pytest.mark.parametrize(
    "text,labels",
    [
        (
            "A 1.5 × 10^3 kg car and a 2.0 × 10^3 kg truck are dropped together from 20 m. How "
            "long does each take to land?",
            ("1500 kg", "2000 kg"),
        ),
        # A label is the mass at the given figures, however long the question writes it.
        (
            "A 1.2500000000001 kilograms ball and a 3 kg ball are dropped together from 5 m. How "
            "long does each take to land?",
            ("1.25 kg", "3 kg"),
        ),
    ],
)
def test_side_by_side_labels_each_mass_as_read(text: str, labels: tuple[str, str]) -> None:
    intent = extract_physics_intent(text)
    assert intent is not None
    assert tuple(body.label for body in intent.beside) == labels


@pytest.mark.parametrize("direction", [1, -1])
def test_vectors_measure_the_signed_motion_from_the_actual_start(direction: int) -> None:
    scene = line_scene([LineBody(0, direction * 2, x0=3)], 5, alt="cart")
    assert scene
    vectors = {v.role: v for v in scene.vectors}
    motion, measure = vectors["motion"], vectors["measure"]
    assert motion.dx == direction * 2 and motion.label == f"a = {direction * 2} m/s²"
    assert measure.label == f"Δx = {direction * 25} m"
    assert measure.anchor[0] == 3
    assert measure.anchor[0] + measure.dx == scene.bodies[0].path[-1][0]
    assert scene.y_min < measure.anchor[1] < 0 < motion.anchor[1] < scene.y_max


def test_vectors_measure_the_net_change_and_omit_inapplicable_acceleration() -> None:
    stopped = line_scene([LineBody(10, -2, halts=True)], 9, alt="braking")
    assert stopped and [v.label for v in stopped.vectors] == ["Δx = 25 m"]
    back = line_scene([LineBody(10, -2)], 10, alt="returns")
    assert back and [v.role for v in back.vectors] == ["motion"]
    chase = line_scene([LineBody(5), LineBody(1, x0=3)], 4, alt="chase")
    assert chase and not chase.vectors
