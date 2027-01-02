"""A letter in a drawn shape may have a unique size from the givens without optimization."""

import json

import pytest

from app.modules.math.drawing.build import drawn_fence


def _height(given: str, reply: str, height: str = "L") -> float:
    question = f"A rectangle has {given} and width 5 cm. Find its length and draw it to scale."
    item = {"item": "rectangle", "width": "5 cm", "height": height}
    fence = drawn_fence(json.dumps({"kind": "shape", "items": [item]}), [question], reply)
    assert fence
    spec = json.loads(fence.splitlines()[1])
    return float(max(point["y"] for point in spec["points"]))


@pytest.mark.parametrize(("given", "length"), [("perimeter 30 cm", 10), ("area 35 cm²", 7)])
def test_the_size_the_reply_finds_is_drawn_to_scale(given: str, length: int) -> None:
    assert _height(given, f"L = {length} cm") == length


def test_a_size_the_description_worked_out_is_drawn_when_the_givens_agree() -> None:
    assert _height("perimeter 30 cm", "L = 10 cm", height="10 cm") == 10
    assert _height("perimeter 30 cm", "L = 11 cm", height="11 cm") != 11


def test_a_claim_without_agreeing_givens_cannot_set_the_scale() -> None:
    assert _height("perimeter 30 cm", "L = 11 cm") != 11
    assert _height("area 35 m²", "L = 7 cm") != 7


@pytest.mark.parametrize(
    ("item", "size", "letter", "given", "reply", "shown"),
    [
        ("square", "side", "s", "area 49 cm²", "s = 7 cm", "s = 7 cm"),
        ("circle", "radius", "r", "area 50 cm²", "r = 3.99 cm", "3.99 cm"),
        ("circle", "radius", "r", "circumference 31.4 cm", "r = 5 cm", "5 cm"),
    ],
)
def test_a_one_size_shape_is_labelled_with_the_size_its_measure_settles(
    item: str, size: str, letter: str, given: str, reply: str, shown: str
) -> None:
    question = f"A {item} has {given}. Find its {size} {letter} and draw it."
    block = json.dumps({"kind": "shape", "items": [{"item": item, size: letter}]})
    fence = drawn_fence(block, [question], reply)
    assert fence and shown in fence
    wrong = drawn_fence(block, [question], f"{letter} = 9 cm")
    assert wrong is None or "9 cm" not in wrong.splitlines()[1]


def test_a_stated_pi_leaves_the_radius_to_the_working() -> None:
    question = "A circle has circumference 94.2 cm. Taking π = 3.14, find its radius r and draw it."
    block = json.dumps({"kind": "shape", "items": [{"item": "circle", "radius": "r"}]})
    fence = drawn_fence(block, [question], "r = 15 cm")
    assert fence and "14.99" not in fence


def test_a_stated_pi_leaves_a_cones_height_to_the_working() -> None:
    question = (
        "A cone has volume 785 cm³ and radius 5 cm. Taking π = 3.14, find its height h and draw it."
    )
    cone = {"item": "cone", "radius": "5 cm", "height": "h"}
    block = json.dumps({"kind": "shape", "items": [cone]})
    fence = drawn_fence(block, [question], "h = 30 cm")
    assert fence and "29.98" not in fence


def test_a_stated_radius_is_no_circumference() -> None:
    question = "A circle has radius 5 cm. Find its circumference and draw it."
    block = json.dumps({"kind": "shape", "items": [{"item": "circle", "radius": "r"}]})
    fence = drawn_fence(block, [question], "r = 0.8 cm")
    assert not fence or ("0.8" not in fence and "0.79" not in fence)


def test_a_curved_surface_is_not_the_whole_one() -> None:
    question = (
        "A cone has curved surface area 300 cm² and radius 5 cm. Find its height h and draw it."
    )
    cone = {"item": "cone", "radius": "5 cm", "height": "h"}
    block = json.dumps({"kind": "shape", "items": [cone]})
    assert "13.18" not in (drawn_fence(block, [question], "h = 13.18 cm") or "")


def test_a_hyphenated_perimeter_is_given() -> None:
    question = "A square has a 28-cm perimeter. Find its side s and draw it."
    block = json.dumps({"kind": "shape", "items": [{"item": "square", "side": "s"}]})
    assert "7 cm" in (drawn_fence(block, [question], "s = 7 cm") or "")
