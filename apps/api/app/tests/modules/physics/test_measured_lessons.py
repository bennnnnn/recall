"""A teaching picture gets its data from the student, including on unlabelled questions."""

import json
import math

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.scene_drawing.quantity_roles import setup_prompt
from app.modules.physics.schemas import SimulationBlockSpec


def lesson(question: str, system: str, roles: str) -> list[SimulationBlockSpec]:
    block = json.dumps({"kind": "setup", "system": system, "roles": roles.split()})
    return [
        SimulationBlockSpec.model_validate_json(fence.splitlines()[1])
        for fence in problem_fences([block], question, [], False)
    ]


def test_force_projection_has_two_legs() -> None:
    q = "I push with 20 N at 30 degrees above the floor. How much is up and how much across?"
    assert "resolve" in (setup_prompt(q) or "")
    (scene,) = lesson(q, "resolve", "force above")
    total, x, y = scene.vectors
    assert (total.dx, total.dy) == pytest.approx((10 * math.sqrt(3), 10), rel=1e-5)
    assert (x.dx, y.dy) == pytest.approx((total.dx, total.dy))
    assert (x.dy, y.dx) == (0, 0)
    assert lesson(q, "resolve", "above force") == [scene]


def test_different_unit_and_direction() -> None:
    q = "30° below the horizontal at 72 km/h. What are the velocity components?"
    (scene,) = lesson(q, "resolve", "below velocity")
    assert scene.vectors[0].dy == pytest.approx(-10)


def test_horizontal_flight_uses_the_stated_gravity() -> None:
    q = "A ball rolls off a 1.25 m desk at 3 m/s. How far out does it land? g=10 m/s²"
    assert "horizontal_launch" in (setup_prompt(q) or "")
    (scene,) = lesson(q, "horizontal_launch", "height speed g")
    assert {v.label for v in scene.vectors} >= {"R = 1.50 m", "h = 1.25 m"}


def test_fixed_string_keeps_mode_and_length() -> None:
    q = "At 150 Hz my 120 cm string has 3 loops between fixed ends. What's the wave speed?"
    assert "string_mode" in (setup_prompt(q) or "")
    (scene,) = lesson(q, "string_mode", "frequency length loops")
    assert scene.wave
    assert scene.wave.nodes == pytest.approx([0, 0.4, 0.8, 1.2])
    assert len(scene.wave.frames) > 1


@pytest.mark.parametrize(
    ("q", "system", "roles"),
    [
        ("10 N at 30 degrees", "resolve", "velocity above"),
        ("10 N at 120 degrees", "resolve", "force above"),
        ("10 N at 30 degrees for 4 s", "resolve", "force above"),
        ("String of 1 m with 2.5 loops at 70 Hz", "string_mode", "length loops frequency"),
        ("String of 1 m with 3 loops at 0 Hz", "string_mode", "length loops frequency"),
        ("Launch from 2 m at 3 m/s with air resistance", "horizontal_launch", "height speed"),
        ("Launch from 2 m at 3 m/s with g=0 m/s²", "horizontal_launch", "height speed g"),
    ],
)
def test_reject_incompatible_measurements(q: str, system: str, roles: str) -> None:
    assert not lesson(q, system, roles)


def test_written_counts_use_the_same_order_for_reading_and_rendering() -> None:
    q = "Four loops on a 2 m string between two fixed points at 100 Hz. What is its speed?"
    roles = "loops length ends frequency"
    prompt = setup_prompt(q) or ""
    choice = {"kind": "setup", "system": "string_mode", "choice": 1}
    assert json.dumps(choice) in prompt
    assert '"roles"' not in prompt
    assert problem_fences([json.dumps(choice)], q, [], False)
    for invalid in (
        {"choice": 0},
        {"choice": 2},
        {"choice": True},
        {"roles": roles.split()},
        {"system": "motor"},
    ):
        assert not problem_fences([json.dumps(choice | invalid)], q, [], False)
    assert "loops=4, length=2 m, ends=2, frequency=100 Hz" in prompt
    (scene,) = lesson(q, "string_mode", roles)
    assert scene.wave and len(scene.wave.nodes) == 5
    assert not lesson(q, "string_mode", "ends length loops frequency")


def test_counts_can_be_listed_separately_without_reordering_measurements() -> None:
    q = "Four loops on a 2 m string between two fixed points at 100 Hz. What is its speed?"
    (scene,) = lesson(q, "string_mode", "loops length frequency ends")
    assert scene.wave and len(scene.wave.nodes) == 5
    assert not lesson(q, "string_mode", "ends length frequency loops")
    assert not lesson(q, "string_mode", "loops frequency length ends")


def test_choice_selects_one_of_multiple_directions() -> None:
    q = "A 12 N force acts at 30° below level."
    scenes = []
    for index in (1, 2):
        choice = json.dumps({"kind": "setup", "system": "resolve", "choice": index})
        assert choice in (setup_prompt(q) or "")
        (fence,) = problem_fences([choice], q, [], False)
        scenes.append(SimulationBlockSpec.model_validate_json(fence.splitlines()[1]))
    assert [s.vectors[0].dy for s in scenes] == pytest.approx([6, -6])
