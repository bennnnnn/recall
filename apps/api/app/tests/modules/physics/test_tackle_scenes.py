"""A block and tackle has one continuous rope and n load-bearing spans."""

import math
from itertools import pairwise

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.schemas import SimulationBlockSpec


@pytest.mark.parametrize("n", range(2, 9))
def test_spans_and_effort(n: int) -> None:
    q = f"Draw an ideal pulley system with {n} supporting strands and a load of 840 N."
    (fence,) = problem_fences([], q, [], True)
    scene = SimulationBlockSpec.model_validate_json(fence.splitlines()[1])
    assert scene.tackle
    rope = scene.tackle.rope
    assert len(scene.tackle.wheels) == n
    assert rope[0][1] == (-4 if n % 2 else 4)
    assert rope[-1] == scene.vectors[1].anchor
    assert scene.vectors[0].dy == pytest.approx(scene.vectors[1].dy * n, rel=1e-5)
    assert scene.vectors[0].dy == -840
    spans = [a[0] for a, b in pairwise(rope[:-1]) if a[1] * b[1] < 0]
    assert spans == [2 * i for i in range(n)]
    for i, wheel in enumerate(scene.tackle.wheels):
        assert wheel.mount[0] == wheel.centre[0]
        assert all(
            math.dist(wheel.centre, p) == pytest.approx(wheel.radius, abs=1e-4)
            for p in rope[1 + i * 17 : 1 + (i + 1) * 17]
        )


def test_lift_is_not_a_second_force() -> None:
    q = (
        "An ideal pulley system has four supporting rope segments. What effort lifts 800 N? "
        "How much rope must I pull to lift the load 2 m? Draw the rope path."
    )
    (fence,) = problem_fences([], q, [], True)
    assert "Effort 200 N" in fence
    assert not problem_fences([], q, [], False)
    assert not problem_fences([], q, ["Assume rope friction."], True)


@pytest.mark.parametrize(
    "setup",
    [
        "non-ideal pulley with four supporting strands",
        "ideal pulley with 4 supporting strands and an efficiency of 80%",
        "ideal pulley with 3.5 supporting strands",
        "ideal pulley with 2 supporting strands and 3 supporting ropes",
        "ideal pulley with 24 supporting strands",
        "ideal pulley with 3 supporting strands and an effort of 50 N",
        "ideal pulley with four supporting strands pulling upward",
        "ideal pulley with four supporting strands, pulling the free end up,",
        "ideal pulley with two movable pulleys and four supporting strands",
        "ideal pulley with four supporting strands and radius 3 m",
    ],
)
def test_incomplete_or_different_machine(setup: str) -> None:
    assert not problem_fences([], f"Draw an {setup} and a 400 N load.", [], True)


@pytest.mark.parametrize(
    "asked", ["free-body diagram of the load", "force diagram", "all the forces"]
)
def test_the_rope_path_is_no_free_body_diagram(asked: str) -> None:
    setup = "An ideal pulley system has four supporting strands and a load of 840 N. "
    assert problem_fences([], f"{setup}Draw the rope path.", [], True)
    assert not problem_fences([], f"{setup}Draw {asked}.", [], True)


@pytest.mark.parametrize(
    ("question", "drawn"),
    [
        (
            "Draw an ideal pulley system with four supporting strands and a load of 840 N, pulling the free end to the right.",
            False,
        ),
        (
            "Draw an ideal pulley system with four supporting strands and a load of 840 N, pulling the free end down.",
            True,
        ),
    ],
)
def test_a_tackle_pulled_sideways_is_not_drawn(question: str, drawn: bool) -> None:
    from app.modules.physics.scene_drawing.figure_read import problem_fences

    assert bool(problem_fences([], question, [], True)) is drawn
