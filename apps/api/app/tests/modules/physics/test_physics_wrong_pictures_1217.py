"""Pictures the physics round of 2026-12-17 drew wrong (class G), each a real turn of it."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.physics.field_lines.build import field_fences
from app.modules.physics.force_pictures import force_picture
from app.modules.physics.scene_drawing.figure_read import problem_fences

_CARS = (
    "a 1000 kg car going east at 20 m/s collides with a 1500 kg car going north at 15 m/s "
    "and they lock together. velocity after?"
)


def _specs(fences: list[str]) -> list[dict[str, Any]]:
    return [json.loads(fence.split("\n", 1)[1].rsplit("```", 1)[0]) for fence in fences]


@pytest.mark.parametrize(
    ("first", "label"), [("east", "48.37° N of E"), ("north", "41.63° E of N")]
)
def test_the_wrecks_angle_is_measured_from_the_first_cars_way(first: str, label: str) -> None:
    """T6 #6: the answer's 48.4° north of east was drawn as 41.63° from north."""
    east = {"name": "car 1", "size": "20 m/s", "direction": "east", "mass": "1000 kg"}
    north = {"name": "car 2", "size": "15 m/s", "direction": "north", "mass": "1500 kg"}
    arrows = [east, north] if first == "east" else [north, east]
    block = {"kind": "vectors", "layout": "bodies", "quantity": "velocity", "arrows": arrows}
    specs = _specs(problem_fences([json.dumps({**block, "after": "together"})], _CARS, [], True))
    (after,) = [spec for spec in specs if spec.get("angles")]
    assert [angle["label"] for angle in after["angles"]] == [label]


def test_a_wires_field_is_never_drawn_as_a_charges() -> None:
    """T12 #13: the field around a current-carrying wire was drawn as a point charge's."""
    wire = "a long straight wire carries 5 A. magnetic field 2 cm away?"
    body = json.dumps({"kind": "field", "charges": [{"sign": "+"}]})
    assert field_fences([body], ["show the field lines around the wire", wire]) == []
    charges = "draw the field lines between a positive and a negative charge"
    pair = json.dumps({"kind": "field", "charges": [{"sign": "+"}, {"sign": "-"}]})
    assert len(field_fences([pair], [charges])) == 1


@pytest.mark.parametrize(("degrees", "slides"), [(25, True), (15, False)])
def test_a_block_that_slides_is_drawn_sliding(degrees: int, slides: bool) -> None:
    """T3 #4: "Yes, it starts sliding." beside a box standing still on the ramp."""
    question = f"a 20 kg box sits on a {degrees}° ramp. μs = 0.4. does it slide?"
    block = {"kind": "forces", "body": "box", "forces": ["weight", "normal", "friction"]}
    (spec,) = _specs(problem_fences([json.dumps(block)], "draw it", [question], True))
    path = spec["bodies"][0]["path"]
    assert (path[0] != path[-1]) is slides
    held = force_picture("a box is held at rest on a 25° ramp. draw the forces on the box")
    assert held is not None and held.spec.bodies[0].path[0] == held.spec.bodies[0].path[-1]


# Review of #3121.
@pytest.mark.parametrize(
    ("texts", "drawn"),
    [
        (["draw the electric field lines around a positron"], True),
        (["draw it", "what does the electric field of an isolated point charge look like?"], True),
        (
            [
                "a wire carries 5 A for 10 s. how much charge flows through it? draw the field "
                "lines around the wire"
            ],
            False,
        ),
        (["Q. draw the field lines around the wire carrying 2 A"], False),
        # In another app language (review of #3121, round 2): the charge need not be named in
        # English, and a wire is a wire in any.
        (["Dibuja las líneas de campo eléctrico de una carga positiva"], True),
        (["Нарисуйте линии электрического поля положительного заряда"], True),
        (["Dibuja las líneas de campo alrededor de un cable que lleva 2 A"], False),
        (["draw the magnetic field lines of a bar magnet"], False),
    ],
)
def test_a_charges_field_is_drawn_for_a_charge_the_chat_names(
    texts: list[str], drawn: bool
) -> None:
    body = json.dumps({"kind": "field", "charges": [{"sign": "+"}]})
    assert bool(field_fences([body], texts)) is drawn


def test_a_wreck_along_an_axis_gets_no_arc() -> None:
    """Cars going east, west and north that lock together move due north: no arc, never
    "90° N of E"."""
    from app.modules.physics.scene_drawing.vector_layout import _off_axis

    assert _off_axis(0.0, 1.0, 0.0, compass=True) == []
    (arc,) = _off_axis(0.6, 0.8, 0.0, compass=True)
    assert arc.label == "53.13° N of E"
