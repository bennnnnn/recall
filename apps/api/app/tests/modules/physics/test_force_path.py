"""Units, endpoints and signed areas at the picture boundary."""

import json

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences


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
        "linearly from 2 N to 10 N over 4 m at 30 degrees",
        "linearly from 2 N to 10 N over 4 m then falls to zero",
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
        "perpendicular to the displacement",
        "opposite to the motion",
        "not parallel to the displacement",
        "parallel and perpendicular to the velocity",
    ],
)
def test_force_magnitude_is_not_a_projection(direction: str) -> None:
    q = f"A force {direction} increases linearly from 2 N to 10 N over 4 m. Plot force against displacement and find the work."
    assert not problem_fences([], q, [], True)


def test_axis_separator_is_not_a_direction() -> None:
    q = "A force increases linearly from 2 N to 10 N over 4 m. Plot force against displacement."
    (fence,) = problem_fences([], q, [], True)
    assert json.loads(fence.splitlines()[1])["title"] == "Signed area = 24 N·m"
