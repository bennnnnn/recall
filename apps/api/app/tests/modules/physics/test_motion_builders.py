"""Each motion builder, driven by signed values over a grid of situations.

One builder per kind of motion: a collision's bodies on one line (``_collision_scene``) and a
body moving up or down under gravity (``vertical_scene``). Each test walks the grid of signs a
question can give (the sign of the starting velocity, a reversal, stopping on the ground, a
body at rest, sticking or bouncing) and checks the path the phone would walk: where it starts,
where it ends, which way it moves, and how many bodies move.
"""

from __future__ import annotations

import itertools
import math

import pytest

from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.solver import solve_physics
from app.modules.physics.solvers.momentum import _collision_scene
from app.modules.physics.solvers.motion_scenes import vertical_scene


def _sign(value: float, tolerance: float = 1e-9) -> int:
    return 0 if abs(value) <= tolerance else (1 if value > 0 else -1)


# --- collisions ------------------------------------------------------------------------

# (m1, m2, v1, v2): one body at rest or both moving, the same way or toward each other, from
# either side, equal or unequal masses.
_COLLISIONS = [
    (2.0, 1.0, 3.0, 0.0),
    (1.0, 1.0, 6.0, 0.0),
    (1.0, 3.0, -4.0, 0.0),
    (2.0, 2.0, 4.0, -2.0),
    (2.0, 2.0, -4.0, 2.0),
    (3.0, 1.0, 5.0, 2.0),
    (1.0, 3.0, -5.0, -2.0),
    (1.0, 4.0, 0.0, -3.0),
    (5.0, 1.0, 0.0, 2.0),
]


@pytest.mark.parametrize("elastic", [False, True], ids=["stick", "bounce"])
@pytest.mark.parametrize("m1,m2,v1,v2", _COLLISIONS)
def test_collision_scene_walks_both_bodies_into_contact_and_out(
    m1: float, m2: float, v1: float, v2: float, elastic: bool
) -> None:
    intent = PhysicsIntent(
        kind="momentum",
        physics_op="final_velocity",
        physics_params={"m1": m1, "m2": m2, "v1": v1, "v2": v2, "elastic": float(elastic)},
    )
    result = solve_physics(intent)
    total = m1 + m2
    if elastic:
        u1 = ((m1 - m2) * v1 + 2 * m2 * v2) / total
        u2 = ((m2 - m1) * v2 + 2 * m1 * v1) / total
    else:
        u1 = u2 = (m1 * v1 + m2 * v2) / total

    (scene,) = result.simulation_specs
    assert scene.type == "collision"
    first, second = scene.bodies
    assert len(scene.bodies) == 2
    contact = first.radius + second.radius
    path1 = [point[0] for point in first.path]
    path2 = [point[0] for point in second.path]
    middle = len(path1) // 2
    # They touch at the middle of the clock and never pass through each other.
    assert abs(path2[middle] - path1[middle]) == pytest.approx(contact, abs=1e-3)
    assert all(abs(b - a) >= contact - 1e-3 for a, b in zip(path1, path2, strict=True))
    # Each moves the way its signed velocity says, before and after: a body at rest stays.
    for path, before, after in ((path1, v1, u1), (path2, v2, u2)):
        assert _sign(path[middle] - path[0], 1e-6) == _sign(before)
        assert _sign(path[-1] - path[middle], 1e-6) == _sign(after)
    # Stuck, the pair keeps its spacing; bounced, the gap opens again.
    gap_after = abs(path2[-1] - path1[-1])
    if elastic:
        assert gap_after > contact
    else:
        assert gap_after == pytest.approx(contact, abs=1e-3)


@pytest.mark.parametrize(
    "m1,m2,u1,u2",
    [(4.0, 1.0, -0.5, 2.0), (1.0, 4.0, 2.0, -0.5)],
    ids=["first-leaves-left", "first-leaves-right"],
)
def test_collision_scene_two_bodies_at_rest_push_apart(
    m1: float, m2: float, u1: float, u2: float
) -> None:
    scene = _collision_scene(m1, m2, 0.0, 0.0, u1, u2, recoil="apart")
    path1 = [point[0] for point in scene.bodies[0].path]
    path2 = [point[0] for point in scene.bodies[1].path]
    assert path1[0] == path1[5] and path2[0] == path2[5]
    assert _sign(path1[-1] - path1[0]) == _sign(u1)
    assert _sign(path2[-1] - path2[0]) == _sign(u2)
    contact = scene.bodies[0].radius + scene.bodies[1].radius
    assert all(abs(b - a) >= contact - 1e-3 for a, b in zip(path1, path2, strict=True))


# --- up and down under gravity ---------------------------------------------------------

_G = 9.8


def _height(h0: float, v0: float, t: float) -> float:
    return h0 + v0 * t - 0.5 * _G * t * t


def _landing(h0: float, v0: float) -> float:
    return (v0 + math.sqrt(v0 * v0 + 2 * _G * h0)) / _G


# (h0, v0, t_end): dropped, thrown down, thrown up to the top, up and back past the launch,
# each from a height or from the ground, stopping mid-flight or on the ground.
_VERTICAL = [
    (20.0, 0.0, 1.0),
    (20.0, 0.0, None),
    (20.0, -5.0, 1.0),
    (20.0, -5.0, None),
    (0.0, 15.0, 15.0 / _G),
    (0.0, 15.0, None),
    (10.0, 12.0, 0.5),
    (10.0, 12.0, None),
]


@pytest.mark.parametrize("h0,v0,t_end", _VERTICAL)
def test_vertical_scene_follows_the_signed_launch(
    h0: float, v0: float, t_end: float | None
) -> None:
    ground = t_end is None
    end = _landing(h0, v0) if t_end is None else t_end
    scene = vertical_scene(h0, v0, _G, end, ground=ground)
    assert scene is not None
    (body,) = scene.bodies
    heights = [point[1] for point in body.path]
    assert all(point[0] == 0.0 for point in body.path)
    # The path is the solved heights shifted by one base: start and end differ by the fall.
    expected = _height(h0, v0, end)
    assert heights[-1] - heights[0] == pytest.approx(expected - h0, abs=1e-6 * max(h0, 1.0))
    if ground:
        assert expected == pytest.approx(0.0, abs=1e-6)
        assert min(heights) == pytest.approx(heights[-1])
    # Its first move is the launch's way, down from rest; it turns back once, at the top.
    first = _sign(heights[1] - heights[0], 1e-12)
    assert first == (_sign(v0) or -1)
    # A flat step at the top (two samples either side of it) is no turn of its own.
    moves = [_sign(after - before, 1e-12) for before, after in itertools.pairwise(heights)]
    moves = [move for move in moves if move]
    turns = sum(1 for before, after in itertools.pairwise(moves) if before != after)
    reverses = v0 > 0 and end > v0 / _G * 1.05
    assert turns == (1 if reverses else 0)
    title = {1: "thrown_up", 0: "free_fall", -1: "thrown_down"}[_sign(v0)]
    assert scene.title_key == title
