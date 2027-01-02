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


# Review of #3127, round 2.

_PULLED = "A 200 g mass hangs from a spring. It is pulled down 4 cm and released."


@pytest.mark.parametrize(
    "earlier, values",
    [
        # A pull with no stiffness and no stretch: the reader took the pull for the stretch.
        ([_PULLED], {"mass": "200 g", "amplitude": "4 cm"}),
        ([_PULLED], {"mass": "200 g", "stretch": "4 cm"}),
        # The weight's stretch is no swing, nor a spring's length.
        (
            ["a spring stretches 4 cm when a 200 g mass hangs from it"],
            {"mass": "200 g", "amplitude": "4 cm"},
        ),
        (
            ["A 200 g mass hangs from a spring with k = 50 N/m. The spring is 20 cm long."],
            {"mass": "200 g", "spring_constant": "50 N/m", "amplitude": "20 cm"},
        ),
    ],
)
def test_a_length_no_word_names_draws_nothing(earlier: list[str], values: dict[str, str]) -> None:
    block = {"kind": "scene", "scene": "hanging_spring", "values": values}
    assert _scene("animate it", earlier, block) is None


@pytest.mark.parametrize(
    "question",
    [
        "A 0.5 kg mass hangs from a spring with k = 200 N/m attached to a horizontal ceiling. "
        "Find the period.",
        "A 0.5 kg mass on a vertical spring with k = 200 N/m oscillates. Find the period.",
    ],
)
def test_a_ceiling_or_a_vertical_spring_hangs(question: str) -> None:
    """A surface the mass is not on ("a horizontal ceiling") leaves it hanging."""
    assert solve_physics(extract_physics_intent(question)).simulation_specs[0].ground is False
    block = {
        "kind": "scene",
        "scene": "hanging_spring",
        "values": {"mass": "0.5 kg", "spring_constant": "200 N/m"},
    }
    scene = _scene("animate it", [question], block)
    assert scene is not None and _hangs(scene)


def test_a_hanging_mass_over_a_pulley_hangs_no_spring() -> None:
    """A hang word beside a rig the spring's mass is on: the rig wins."""
    question = (
        "A 2 kg block on a spring with k = 200 N/m is tied over a pulley to a hanging mass. "
        "Find the period."
    )
    block = {
        "kind": "scene",
        "scene": "hanging_spring",
        "values": {"mass": "2 kg", "spring_constant": "200 N/m"},
    }
    assert _scene("animate it", [question], block) is None


@pytest.mark.parametrize(
    "question, ground",
    [
        ("A mass on a spring oscillates with a period of 0.5 s. What is its frequency?", True),
        (
            "A mass hanging from a spring oscillates with a period of 0.5 s. What is its "
            "frequency?",
            False,
        ),
        (
            "A mass hanging from a spring oscillates with an amplitude of 0.1 m and a period of "
            "2 s. What is its maximum speed?",
            False,
        ),
    ],
)
def test_a_period_on_a_spring_draws_its_spring(question: str, ground: bool) -> None:
    """A period said of a spring draws it, as on main, hanging when the words hang it."""
    (scene,) = solve_physics(extract_physics_intent(question)).simulation_specs
    assert scene.type == "spring" and scene.ground is ground


_HORIZONTAL = "A 0.5 kg mass on a horizontal spring of stiffness 50 N/m is pulled 0.1 m from equilibrium and released. Find its period and maximum speed. Show the oscillation."
_HORIZONTAL_BLOCK = {
    "kind": "scene",
    "scene": "horizontal_spring",
    "values": {"mass": "500 g", "spring_constant": "50 N/m", "amplitude": "10 cm"},
}


def test_a_level_spring_uses_the_same_checked_motion_for_a_multipart_question() -> None:
    scene = _scene(_HORIZONTAL, [], _HORIZONTAL_BLOCK)
    connected = _HORIZONTAL.replace("mass on", "mass connected to")
    assert _scene(connected, [], _HORIZONTAL_BLOCK) == scene
    assert scene and scene["type"] == "spring" and scene["ground"]
    path = scene["bodies"][0]["path"]
    assert {y for _, y in path} == {path[0][1]}
    assert [path[i][0] for i in (0, len(path) // 2, -1)] == pytest.approx(
        [0.1, -0.1, 0.1], abs=0.001
    )
    assert "0.63" in scene["alt"]


@pytest.mark.parametrize(
    "setup",
    [
        "vertical spring",
        "pair of springs in parallel",
        "spring on a ramp",
        "damped horizontal spring",
        "spring on a rough table",
        "horizontal spring connected to a pulley",
    ],
)
def test_the_illustration_cannot_flatten_a_different_system(setup: str) -> None:
    assert _scene(_HORIZONTAL.replace("horizontal spring", setup), [], _HORIZONTAL_BLOCK) is None


def test_a_wall_said_to_be_on_the_right_is_never_drawn_on_the_left() -> None:
    right = f"{_HORIZONTAL} The spring is attached to a wall on the right."
    assert _scene(right, [], _HORIZONTAL_BLOCK) is None


def test_the_illustration_cannot_change_a_stated_displacement() -> None:
    assert _scene(_HORIZONTAL.replace("0.1 m", "0.2 m"), [], _HORIZONTAL_BLOCK) is None


@pytest.mark.parametrize("release", ["pulled", "compressed", "stretched"])
@pytest.mark.parametrize(
    "condition",
    [
        "Neglect friction.",
        "There is no damping.",
        "The spring is fixed to a vertical wall.",
        "Take g = 9.8 m/s².",
    ],
)
def test_equivalent_level_spring_releases(release: str, condition: str) -> None:
    question = _HORIZONTAL.replace("pulled", release) + " " + condition
    scene = _scene(question, [], _HORIZONTAL_BLOCK)
    assert scene and scene["ground"]
    wall = scene["anchor"][0]
    lengths = [x - wall for x, _ in scene["bodies"][0]["path"]]
    # A squeezed spring lets go at its shortest, a stretched or pulled one at its longest.
    assert lengths[0] == pytest.approx((min if release == "compressed" else max)(lengths))


@pytest.mark.parametrize("release", ["compressed", "stretched"])
def test_a_solved_spring_starts_where_it_is_released(release: str) -> None:
    question = (
        f"A 0.5 kg mass on a horizontal spring of stiffness 50 N/m is {release} 0.1 m and "
        "released. Find its period."
    )
    result = solve_physics(extract_physics_intent(question))
    sign = -1 if release == "compressed" else 1
    (scene,), (graph,) = result.simulation_specs, result.graph_specs
    assert scene.bodies[0].path[0][0] == pytest.approx(sign * 0.1)
    assert graph.points and graph.points[0][1] == pytest.approx(sign * 0.1)
    assert ("= -" in graph.expr) is (release == "compressed")


@pytest.mark.parametrize(
    "condition",
    [
        "Do not neglect friction.",
        "No damping. Friction acts.",
        "Air resistance acts.",
        "Friction acts but damping is negligible.",
        "Friction acts while air resistance is negligible.",
    ],
)
def test_an_active_force_is_not_excluded(condition: str) -> None:
    assert _scene(_HORIZONTAL + " " + condition, [], _HORIZONTAL_BLOCK) is None


def test_a_squeezed_spring_s_own_graph_starts_where_the_solved_one_does() -> None:
    """The requested displacement graph began at +0.1 m under a solve that began at -0.1 m."""
    from app.modules.physics.scene_drawing.relation_laws import start_phase

    squeezed = "The spring is compressed 0.1 m and released. Draw its displacement-time graph."
    assert start_phase(squeezed) == pytest.approx(-math.pi / 2)
    assert start_phase(squeezed.replace("compressed", "stretched")) == pytest.approx(math.pi / 2)
