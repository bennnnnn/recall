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
        # A spring the words never hang: its stiffness stated, so only the guard refuses it
        # (review of #3127).
        (
            ["a 0.5 kg mass on a smooth table is attached to a spring of k = 200 N/m. period?"],
            {
                "kind": "scene",
                "scene": "hanging_spring",
                "values": {"mass": "0.5 kg", "spring_constant": "200 N/m"},
            },
        ),
        # "Vertical" said of a wall, and a hanging mass over a pulley, hang no spring.
        (
            [
                "A 0.5 kg block on a smooth horizontal table is attached to a spring of k = 200 "
                "N/m fixed to a vertical wall. period?"
            ],
            {
                "kind": "scene",
                "scene": "hanging_spring",
                "values": {"mass": "0.5 kg", "spring_constant": "200 N/m"},
            },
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


# Review of #3127, round 1.


@pytest.mark.parametrize("count", ["10 oscillations", "3 oscillations", "1 oscillation"])
def test_a_counted_swing_keeps_the_checked_period(count: str) -> None:
    """A hidden "hanging" value took a count's place: the solve was declined, a checked 0.40 s
    on main."""
    intent = extract_physics_intent(
        f"A 200 g mass hangs from a spring with k = 50 N/m and makes {count}. Find the period."
    )
    result = solve_physics(intent)
    assert math.isclose(result.quantities[0].value, 2 * math.pi * math.sqrt(0.2 / 50), rel_tol=1e-3)


def test_a_wall_spring_stays_on_the_floor() -> None:
    result = solve_physics(
        extract_physics_intent(
            "A 0.5 kg block on a smooth horizontal table is attached to a spring of k = 200 N/m "
            "fixed to a vertical wall. What is the period?"
        )
    )
    assert result.simulation_specs[0].ground is True


def test_a_hanging_frequency_solve_draws_it_hanging() -> None:
    result = solve_physics(
        extract_physics_intent(
            "a 0.5 kg mass hangs from a spring of k = 200 N/m. what is its frequency?"
        )
    )
    assert result.simulation_specs[0].ground is False


def test_a_small_swing_never_rises_to_its_support() -> None:
    result = solve_physics(
        extract_physics_intent(
            "a 0.5 kg mass hangs from a spring of k = 200 N/m. it is pulled down 5 mm and "
            "released. period?"
        )
    )
    scene = result.simulation_specs[0].model_dump()
    body = scene["bodies"][0]
    top = max(y for _, y in body["path"]) + body["radius"]
    assert top < scene["anchor"][1] and top < scene["y_max"]


def test_a_pull_down_beside_a_stretch_is_drawn() -> None:
    earlier = [
        "a spring stretches 4 cm when a 200 g mass hangs from it. spring constant?",
        "if the mass is pulled down 2 cm and released, what is the period of oscillation?",
    ]
    block = {**_BLOCK, "values": {"mass": "200 g", "stretch": "4 cm", "amplitude": "2 cm"}}
    scene = _scene("animate it", earlier, block)
    assert scene is not None and _hangs(scene)
    path = scene["bodies"][0]["path"]
    assert math.isclose(max(y for _, y in path) - min(y for _, y in path), 0.04, abs_tol=1e-3)


def test_a_stated_g_holds_no_period() -> None:
    question = (
        "a 0.5 kg mass hangs from a spring of k = 200 N/m. Take g = 9.8 m/s^2. What is its period?"
    )
    block = {
        "kind": "scene",
        "scene": "hanging_spring",
        "values": {"mass": "0.5 kg", "spring_constant": "200 N/m"},
    }
    assert _scene("animate it", [question], block) is not None


def test_a_stiffness_alone_animates() -> None:
    block = {
        "kind": "scene",
        "scene": "hanging_spring",
        "values": {"mass": "0.5 kg", "spring_constant": "200 N/m"},
    }
    scene = _scene("Animate a 0.5 kg mass hanging from a spring with k = 200 N/m", [], block)
    assert scene is not None and _hangs(scene)
