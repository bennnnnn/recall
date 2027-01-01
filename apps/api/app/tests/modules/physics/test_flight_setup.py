"""Keep the launch and all its constraints when several quantities share an ask."""

import json

import pytest

from app.modules.physics.ask import quantity_questions
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.schemas import SimulationBlockSpec

_LAUNCH = "A ball is thrown horizontally at 8 m/s from a 20 m cliff. Use g=10 m/s². "


@pytest.mark.parametrize(
    "asks",
    [
        "flight time, range and impact speed",
        "impact speed and range",
        "range, time of flight, and impact speed",
    ],
)
def test_launch_from_shared_quantities(asks: str) -> None:
    q = f"{_LAUNCH}Calculate the {asks}. Animate it with labels."
    desc = json.dumps(
        {
            "kind": "scene",
            "scene": "projectile",
            "horizontal": True,
            "values": {"height": "20 m", "speed": "8 m/s"},
        }
    )
    (fence,) = problem_fences([], q, [], True)
    assert [fence] == problem_fences([desc], q, [], True)
    scene = SimulationBlockSpec.model_validate_json(fence.split("\n")[1])
    assert scene.type == "projectile_motion"
    path = scene.bodies[0].path
    assert path
    assert path[-1][0] == pytest.approx(16)
    assert path[0][1] - path[-1][1] == pytest.approx(20)
    assert not problem_fences([desc.replace("8 m/s", "9 m/s")], q, [], True)
    assert len(quantity_questions(q, 8)) == (3 if "," in asks else 2)
    assert not problem_fences([], q, [], False)


@pytest.mark.parametrize("condition", ["with air resistance", "if the speed doubles", "after 1 s"])
def test_conditions_stay_with_the_problem(condition: str) -> None:
    q = f"{_LAUNCH}Find flight time, range and impact speed {condition}. Animate it."
    parts = quantity_questions(q, 8)
    assert not parts or all(condition in part for part in parts)
    assert not problem_fences([], q, [], True)


def test_length_and_speed_alone_are_no_launch() -> None:
    assert not problem_fences([], "A car travels 20 m at 8 m/s. Animate the car.", [], True)
