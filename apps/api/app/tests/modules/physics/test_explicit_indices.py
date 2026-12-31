"""Explicit and implied refractive indices agree in the answer and scene."""

import json
import math

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.solver import solve_physics


@pytest.mark.parametrize(
    ("medium", "first", "second"),
    [
        ("air", "1", "1.5"),
        ("air", "1.0003", "1.5"),
        ("a vacuum", "1", "2"),
        ("water", "1.33", "1.5"),
        ("glass", "1.5", "1"),
    ],
)
def test_explicit_indices_drive_both_refraction_paths(medium: str, first: str, second: str) -> None:
    dest = "air" if second == "1" else "glass"
    question = (
        f"Light goes from {medium} (n = {first}) into {dest} (n = {second}) "
        "at 30° to the normal. Find the refraction angle."
    )
    intent = extract_physics_intent(question)
    assert intent is not None and intent.physics_op == "snell_refraction_angle"
    result = solve_physics(intent)
    expected = math.degrees(math.asin(float(first) * 0.5 / float(second)))
    assert result.quantities[0].value == pytest.approx(expected, abs=0.005)
    values = {"angle": "30°", "index_from": first, "index": second}
    block = {"kind": "scene", "scene": "refraction", "values": values}
    (fence,) = problem_fences([json.dumps(block)], question, [], True)
    drawn = json.loads(fence.splitlines()[1])
    assert drawn["alt"] == result.simulation_specs[0].alt
    values.update(index_from=second, index=first)
    assert not problem_fences([json.dumps(block)], question, [], True)


def test_an_explicit_incident_index_cannot_fill_both_media() -> None:
    question = "Light goes from air (n = 1) into glass at 30° to the normal. Find refraction angle."
    assert extract_physics_intent(question) is None
