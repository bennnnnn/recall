"""Units, endpoints and signed areas at the picture boundary."""

import json
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.physics import formal_read
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.scene_drawing.force_path import projected_work
from app.modules.physics.work_direction import direction_angle
from app.services.formal.problem import FormalProblem


@pytest.mark.parametrize(
    ("question", "axis", "vertices", "title"),
    [
        (
            "A pulling force increases linearly from 2 N to 10 N over 4 m. Find the work from a force-displacement graph and show the area.",
            "x (m)",
            [[0, 2], [4, 10]],
            "Signed area = 24 N·m",
        ),
        (
            "The force rises linearly from 0 to 40 N in 0.1 s, then falls linearly to zero by 0.3 s. Plot force against time.",
            "t (s)",
            [[0, 0], [0.1, 40], [0.3, 0]],
            "Signed area = 6 N·s",
        ),
        (
            "F changes linearly from -2 kN to 8 kN in 100 ms. Draw F vs t.",
            "t (s)",
            [[0, -2000], [0.1, 8000]],
            "Signed area = 300 N·s",
        ),
        (
            "F decreases linearly from 0 N to -8 N over 50 cm then rises linearly to 0 N over 50 cm. Plot F-x.",
            "x (m)",
            [[0, 0], [0.5, -8], [1, 0]],
            "Signed area = -4 N·m",
        ),
    ],
)
def test_area(question: str, axis: str, vertices: list[list[float]], title: str) -> None:
    (fence,) = problem_fences([], question, [], True)
    graph = json.loads(fence.splitlines()[1])
    assert graph["points"][::40] == vertices
    assert graph["title"] == title
    assert graph["x_label"] == axis and graph["y_label"] == "F (N)"
    assert graph["shade_to_zero"]
    assert not problem_fences([], question, ["An earlier condition."], True)
    assert not problem_fences([], question, [], False)


@pytest.mark.parametrize(
    "profile",
    [
        "linearly from 2 N to 10 N over 4 s",
        "nonlinearly from 2 N to 10 N over 4 m",
        "non-linearly from 2 N to 10 N over 4 m",
        "not linearly from 2 N to 10 N over 4 m",
        "linearly from 2 N to 10 N over 4 m and falls linearly to zero over the same distance",
        "linearly from 2 N to 10 N over 4 m and stays constant for the same distance",
        "linearly from 2 N to 10 N over 4 m at 30 degrees",
        "linearly from 2 N to 10 N over 4 m then falls to zero",
        "linearly from 2 N to 10 N over 4 m and remains constant for another two metres",
        "linearly from 2 N to 10 N over 4 m then calculate the effect of another 2 m",
        "linearly from 2 N to 10 N over 4 m then changes linearly to zero by 3 m",
        "linearly from 2 N to 10 N over 4 m then changes linearly from 5 N to 0 N in 1 m",
        "linearly to 10 N over 4 m",
        "linearly from 2 N to 10 N over 0 m",
    ],
)
def test_reject_an_incomplete_or_incompatible_path(profile: str) -> None:
    assert not problem_fences(
        [], f"Force changes {profile}. Plot force versus displacement.", [], True
    )


@pytest.mark.parametrize(
    "direction",
    [
        "not parallel to the displacement",
        "parallel and perpendicular to the velocity",
    ],
)
def test_force_magnitude_is_not_a_projection(direction: str) -> None:
    q = f"A force {direction} increases linearly from 2 N to 10 N over 4 m. Plot force against displacement and find the work."
    assert not problem_fences([], q, [], True)


@pytest.mark.parametrize(
    ("direction", "work"), [("perpendicular", 0), ("opposite", -24), ("parallel", 24)]
)
def test_projected_work_does_not_change_the_given_force(direction: str, work: int) -> None:
    q = f"A force {direction} to the motion increases linearly from 2 N to 10 N over 4 m. Plot force against displacement and find the work."
    (fence,) = problem_fences([], q, [], True)
    graph = json.loads(fence.splitlines()[1])
    assert graph["points"][::40] == [[0, 2], [4, 10]]
    assert graph["title"] == f"Work = {work} J"
    assert graph.get("shade_to_zero", False) == (work == 24)


def test_axis_separator_is_not_a_direction() -> None:
    q = "A force increases linearly from 2 N to 10 N over 4 m. Plot force against displacement."
    (fence,) = problem_fences([], q, [], True)
    assert json.loads(fence.splitlines()[1])["title"] == "Signed area = 24 N·m"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("direction", "target", "valid"),
    [
        ("perpendicular", "work", False),
        ("opposite", "work", False),
        ("at 90 degrees", "work", False),
        ("at 180 degrees", "work", False),
        ("parallel", "work", True),
        ("opposite", "magnitude of the work", True),
        ("perpendicular", "magnitude of the work", False),
    ],
)
async def test_formal_work_must_agree_with_the_projection(
    direction: str, target: str, valid: bool
) -> None:
    q = f"A force {direction} to the displacement increases linearly from 2 N to 10 N over 4 m. Plot force against displacement and find the {target}."
    # Simulate only the external reader. Its trapezoid ignores direction.
    setup = FormalProblem.model_validate(
        {
            "givens": [
                {"symbol": symbol, "value": str(value), "unit": unit, "quote": f"{value} {unit}"}
                for symbol, value, unit in [("a", 2, "N"), ("b", 10, "N"), ("d", 4, "m")]
            ],
            "unknowns": [{"symbol": "W", "unit": "J"}],
            "equations": ["W = (a+b)*d/2"],
            "asked": [{"symbol": "W", "unit": "J", "answer": 24}],
        }
    )
    with patch.object(formal_read, "read_physics_setup", AsyncMock(return_value=setup)):
        answer = await formal_read.formal_answer(q, Settings())
    if valid:
        assert answer and answer.values[0].value == 24
    else:
        assert answer is None


@pytest.mark.parametrize(
    "instruction",
    [
        "Plot the force-displacement graph, then find the work.",
        "Plot the force-displacement graph, then find the work to 2 significant figures.",
        "Find work then plot force against displacement.",
        "Draw F vs x then calculate the signed area.",
    ],
)
def test_instruction_order_keeps_the_physical_path(instruction: str) -> None:
    q = f"A force increases linearly from 2 N to 10 N over 4 m. {instruction}"
    (fence,) = problem_fences([], q, [], True)
    assert json.loads(fence.splitlines()[1])["title"] == "Signed area = 24 N·m"


@pytest.mark.asyncio
async def test_energy_change_is_not_the_forces_work() -> None:
    q = (
        "A conservative force parallel to the displacement increases linearly "
        "from 2 N to 10 N over 4 m. Find the change in potential energy."
    )
    setup = FormalProblem.model_validate(
        {
            "givens": [
                {"symbol": s, "value": str(v), "unit": u, "quote": f"{v} {u}"}
                for s, v, u in [("a", 2, "N"), ("b", 10, "N"), ("d", 4, "m")]
            ],
            "unknowns": [{"symbol": "U", "unit": "J"}],
            "equations": ["U = -(a+b)*d/2"],
            "asked": [{"symbol": "U", "unit": "J", "answer": -24}],
        }
    )
    with patch.object(formal_read, "read_physics_setup", AsyncMock(return_value=setup)):
        answer = await formal_read.formal_answer(q, Settings())
    assert answer and answer.values[0].value == -24


@pytest.mark.parametrize(("degrees", "work"), [(0, 24), (90, 0), (180, -24)])
def test_explicit_projections(degrees: int, work: int) -> None:
    q = (
        f"A force at {degrees} degrees to the displacement increases linearly "
        "from 2 N to 10 N over 4 m. Find the work. Draw F-x."
    )
    assert projected_work(q) == work
    (fence,) = problem_fences([], q, [], True)
    assert json.loads(fence.splitlines()[1])["title"] == f"Work = {work} J"
    assert projected_work(q.replace("the displacement", "the horizontal")) is None


def test_integrate_only_a_confirmed_whole_path() -> None:
    path = (
        "A force parallel to the displacement increases linearly from 2 N to 10 N over 4 m "
        "then falls linearly to zero over 4 m. "
    )
    assert projected_work(path + "Find the total work.") == 44
    assert projected_work(path + "Find the work during the first phase.") is None
    assert projected_work(path + "Find the work in the last interval.") is None


def test_continuity_after_unit_conversion() -> None:
    q = (
        "Force rises linearly from 0 N to 700 mN over 1 m then falls linearly "
        "from 0.7 N to 0 N over 1 m. Plot F-x."
    )
    (fence,) = problem_fences([], q, [], True)
    assert json.loads(fence.splitlines()[1])["points"][40] == [1, 0.7]
    assert not problem_fences([], q.replace("0.7 N", "0.71 N"), [], True)


def test_scientific_notation_and_unread_arithmetic() -> None:
    q = "A force increases linearly from 2 × 10^3 N to 6 × 10^3 N over 4 m. Plot F-x."
    (fence,) = problem_fences([], q, [], True)
    assert json.loads(fence.splitlines()[1])["points"][::40] == [[0, 2000], [4, 6000]]
    assert not problem_fences([], q.replace("2 × 10^3", "2 × 1000"), [], True)


@pytest.mark.parametrize(
    "asked",
    [
        "A force parallel to the displacement {}. Find the work over the final quarter of the displacement.",
        "A friction force opposite to the displacement {}. Find the work done against friction.",
        "Two identical forces parallel to the displacement {}. Find the total work.",
    ],
)
def test_no_total_is_held_to_another_request(asked: str) -> None:
    assert projected_work(asked.format("increases linearly from 2 N to 10 N over 4 m")) is None


@pytest.mark.parametrize("word", ["anti-parallel", "antiparallel", "anti parallel"])
def test_antiparallel_is_opposite(word: str) -> None:
    q = f"A force {word} to the displacement increases linearly from 2 N to 10 N over 4 m. Find the work."
    assert projected_work(q) == -24
    plain = f"A 10 N force acts {word} to the displacement of 4 m. Find the work."
    assert direction_angle(plain) == 180


def test_a_reversed_phase_does_not_carry_the_last_force_on() -> None:
    q = (
        "The force rises linearly from 0 N to 40 N in 0.1 s, then {} linearly to zero by 0.3 s. "
        "Plot force against time."
    )
    assert problem_fences([], q.format("it falls back"), [], True)
    assert not problem_fences([], q.format("reverses direction and changes"), [], True)


def test_an_ask_to_shade_the_area_keeps_the_graph() -> None:
    q = "A force increases linearly from 2 N to 10 N over 4 m. Plot force against displacement and shade the area."
    (fence,) = problem_fences([], q, [], True)
    assert json.loads(fence.splitlines()[1])["title"] == "Signed area = 24 N·m"
