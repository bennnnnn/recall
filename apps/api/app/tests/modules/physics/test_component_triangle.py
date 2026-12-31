"""A requested resolution uses the checked vector, even with a partial model sketch."""

from __future__ import annotations

import json
import math

import pytest

from app.modules.physics.scene_drawing.build import physics_fences
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.schemas import SimulationBlockSpec


@pytest.mark.parametrize(
    ("quantity", "size", "unit", "direction", "x", "y"),
    [
        ("force", 50, "N", "37 degrees north of east", 39.9317755, 30.0907512),
        ("displacement", 6, "km", "30 degrees west of south", -3, -math.sqrt(27)),
        ("velocity", 20, "m/s", "30 degrees below the horizontal", math.sqrt(300), -10),
    ],
)
def test_both_legs_close_on_the_original_vector(
    quantity: str, size: int, unit: str, direction: str, x: float, y: float
) -> None:
    q = (
        f"A {size} {unit} {quantity} points {direction}. "
        "Find both components and draw the labeled vector triangle."
    )
    arrow = {"size": f"{size} {unit}", "direction": direction}
    description = json.dumps(
        {"kind": "vectors", "layout": "tail", "quantity": quantity, "arrows": [arrow]}
    )
    for blocks in [[], [description]]:
        (fence,) = problem_fences(blocks, q, [], True)
        scene = SimulationBlockSpec.model_validate_json(fence.split("\n")[1])
        original, first, second = scene.vectors
        assert (original.dx, original.dy) == pytest.approx((x, y), rel=5e-6)
        assert first.anchor == original.anchor == [0, 0]
        assert second.anchor == pytest.approx([first.dx, first.dy])
        assert (first.dx + second.dx, first.dy + second.dy) == pytest.approx((x, y), rel=5e-6)
        assert first.dx * second.dx + first.dy * second.dy == pytest.approx(0)
        assert [v.stage for v in scene.vectors] == [0, 1, 2]
        assert all(v.label and unit in v.label for v in scene.vectors)
        assert scene.angles and scene.angles[0].label
    # A draw block emitted in the main response can arrive before the figure read.
    assert physics_fences([description], [q]) == [fence]
    assert not problem_fences([], q, [], False)
    assert not problem_fences([], q, ["Use a tilted reference frame instead."], True)
