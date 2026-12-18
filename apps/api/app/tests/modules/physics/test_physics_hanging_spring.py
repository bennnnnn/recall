"""A mass hanging from a spring is drawn bobbing below its support: "a spring stretches 4 cm
when a 200 g mass hangs from it" then "animate it" drew nothing, and a hanging mass's own
solve drew it sliding on a floor (physics round, 2026-12-17, T8 #3)."""

from __future__ import annotations

import json
import math
from typing import Any

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.solver import solve_physics as _solve
from app.modules.physics.solvers.results import PhysicsResult

_ROUND = [
    "a spring stretches 4 cm when a 200 g mass hangs from it. spring constant?",
    "if the mass is pulled down and released, what is the period of oscillation?",
]
_BLOCK = {
    "kind": "scene",
    "scene": "hanging_spring",
    "values": {"mass": "200 g", "stretch": "4 cm"},
}


def _scene(question: str, earlier: list[str], block: dict[str, Any] = _BLOCK) -> Any:
    fences = problem_fences([json.dumps(block)], question, earlier, True)
    if not fences:
        return None
    return json.loads(fences[0].removeprefix("```simulation\n").split("\n```")[0])


def solve_physics(intent: Any) -> PhysicsResult:
    assert intent is not None
    return _solve(intent)


def _hangs(scene: Any) -> bool:
    path = scene["bodies"][0]["path"]
    return (
        scene["type"] == "spring"
        and scene.get("ground") is not True
        and all(x == 0.0 and y < scene["anchor"][1] for x, y in path)
    )


def test_the_rounds_spring_animates_hanging_at_its_period() -> None:
    scene = _scene("animate it", _ROUND)
    assert scene is not None and _hangs(scene)
    # k = mg/x = 0.2 · 9.81 / 0.04 = 49.05 N/m, T = 2π√(m/k) ≈ 0.40 s.
    period = 2 * math.pi * math.sqrt(0.2 / 49.05)
    assert f"{period:.2f}".rstrip("0") in scene["alt"]


def test_a_stated_stiffness_and_amplitude() -> None:
    question = "a 0.5 kg mass hangs from a spring of k = 200 N/m. it is pulled down 3 cm and released. period?"
    block = {
        "kind": "scene",
        "scene": "hanging_spring",
        "values": {"mass": "0.5 kg", "spring_constant": "200 N/m", "amplitude": "3 cm"},
    }
    scene = _scene("draw it", [question], block)
    assert scene is not None and _hangs(scene)
    path = scene["bodies"][0]["path"]
    # Released from its lowest point, 3 cm below where it hangs at rest.
    assert math.isclose(max(y for _, y in path) - min(y for _, y in path), 0.06, abs_tol=1e-3)
    assert path[0][1] == min(y for _, y in path)


@pytest.mark.parametrize(
    "earlier, block",
    [
        # Two springs are another oscillator.
        (
            ["two springs in series hold a 200 g mass that hangs 4 cm lower. spring constant?"],
            _BLOCK,
        ),
        # A spring the words never hang.
        (
            ["a 200 g mass on a smooth table is attached to a spring stretched 4 cm. period?"],
            _BLOCK,
        ),
        # A mass the question does not state.
        (_ROUND, {**_BLOCK, "values": {"mass": "300 g", "stretch": "4 cm"}}),
    ],
)
def test_other_springs_draw_nothing(earlier: list[str], block: dict[str, Any]) -> None:
    assert _scene("animate it", earlier, block) is None


def test_a_hanging_mass_solve_draws_it_hanging_and_a_flat_one_on_the_floor() -> None:
    hanging = solve_physics(
        extract_physics_intent(
            "a 0.5 kg mass hangs from a spring of k = 200 N/m. it is pulled down 3 cm and "
            "released. period?"
        )
    )
    scene = hanging.simulation_specs[0].model_dump()
    assert scene["ground"] is False and all(y < 0 for _, y in scene["bodies"][0]["path"])
    flat = solve_physics(
        extract_physics_intent(
            "a 0.5 kg mass on a spring of k = 200 N/m oscillates with amplitude 3 cm. period?"
        )
    )
    assert flat.simulation_specs[0].ground is True


def test_a_period_alone_draws_no_spring() -> None:
    result = solve_physics(
        extract_physics_intent("a pendulum has a period of 2 s. what is its frequency?")
    )
    assert result.simulation_specs == [] and result.graph_specs
