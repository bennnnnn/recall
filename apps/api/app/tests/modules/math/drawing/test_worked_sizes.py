"""A letter in a drawn shape may have a unique size from the givens without optimization."""

import json

import pytest

from app.modules.math.drawing.build import drawn_fence


def _height(given: str, reply: str) -> float:
    question = f"A rectangle has {given} and width 5 cm. Find its length and draw it to scale."
    item = {"item": "rectangle", "width": "5 cm", "height": "L"}
    fence = drawn_fence(json.dumps({"kind": "shape", "items": [item]}), [question], reply)
    assert fence
    spec = json.loads(fence.splitlines()[1])
    return float(max(point["y"] for point in spec["points"]))


@pytest.mark.parametrize(("given", "length"), [("perimeter 30 cm", 10), ("area 35 cm²", 7)])
def test_the_size_the_reply_finds_is_drawn_to_scale(given: str, length: int) -> None:
    assert _height(given, f"L = {length} cm") == length


def test_a_claim_without_agreeing_givens_cannot_set_the_scale() -> None:
    assert _height("perimeter 30 cm", "L = 11 cm") != 11
    assert _height("area 35 m²", "L = 7 cm") != 7
