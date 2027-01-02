"""A charge going round in a magnetic field, and the field round a current-carrying wire,
drawn by their solves: "draw the path" after an electron's radius in a field and "show the
field lines around the wire" after a wire's field each drew nothing (physics round,
2026-12-17)."""

from __future__ import annotations

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.page_sense import running, turning, wire_projection
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.solver import solve_physics


def _pictures(text: str) -> list[SimulationBlockSpec]:
    intent = extract_physics_intent(text)
    assert intent is not None
    result = solve_physics(intent)
    assert result is not None
    return list(result.simulation_specs)


def _anticlockwise(spec: SimulationBlockSpec) -> bool:
    (first, second) = spec.bodies[0].path[:2]
    return first[0] * second[1] - first[1] * second[0] > 0


@pytest.mark.parametrize(
    "text, anticlockwise",
    [
        ("an electron moves at 3e6 m/s perpendicular to a 0.2 T field. radius of its path?", True),
        # F = qv x B: a positive charge in a field into the page turns anticlockwise.
        (
            "a proton moves at 2e5 m/s at right angles to a 0.5 T magnetic field directed into "
            "the page. what is the radius of its circular path?",
            True,
        ),
        (
            "an electron moves at 2e5 m/s at right angles to a 0.5 T magnetic field directed "
            "into the page. what is the radius of its circular path?",
            False,
        ),
        (
            "a particle of charge 2e-6 C and mass 1e-9 kg moves at 300 m/s in a 0.5 T field out "
            "of the page. radius of its path?",
            False,
        ),
    ],
)
def test_a_charge_goes_round_its_circle(text: str, anticlockwise: bool) -> None:
    (spec,) = _pictures(text)
    assert spec.type == "orbit" and spec.arrow_labels["centripetal"] == "F = qvB"
    assert _anticlockwise(spec) is anticlockwise


@pytest.mark.parametrize(
    "text, sense",
    [
        ("an electron in a 1 t field", "turns_anticlockwise"),
        ("a charge of 3 × 10^-6 C in a field into the page", "turns_anticlockwise"),
        ("a charge of -3 × 10^-6 C in a field into the page", "turns_clockwise"),
        # A stated direction with no sign, or both signs, turns no known way.
        ("an ion moves in a field into the page", None),
        ("a proton and an electron in a field into the page", None),
        # Review of #3126: toward the viewer and +z are out of the page.
        (
            "A proton moves at 2e6 m/s in a 0.5 T magnetic field pointing toward the viewer. "
            "What is the radius of its path?",
            "turns_clockwise",
        ),
        ("A proton moves in a 0.5 T magnetic field in the +z direction.", "turns_clockwise"),
        # A named particle decides over an unsigned size.
        (
            "An electron (charge 1.6 × 10^-19 C, mass 9.11 × 10^-31 kg) moves at 2e6 m/s "
            "perpendicular to a 0.5 T magnetic field into the page. What is the radius?",
            "turns_clockwise",
        ),
        # A field direction it does not read gives no sense.
        ("A proton moves at 2e6 m/s in a 0.5 T field pointing north. radius?", None),
        # Review of #3126, round 2: a page direction of the charge's motion is no field's.
        (
            "An electron moves into the page at 3e6 m/s in a 0.2 T magnetic field pointing to "
            "the right. What is the radius of its path?",
            None,
        ),
        (
            "A proton moves out of the page at 2e5 m/s in a 0.5 T magnetic field. What is the "
            "radius of its path?",
            None,
        ),
        # "The negative x direction" is no charge's sign: an unsigned charge is positive.
        (
            "A particle of charge 2e-6 C and mass 1e-9 kg moves at 300 m/s in the negative x "
            "direction in a 0.5 T field into the page. radius of its path?",
            "turns_anticlockwise",
        ),
        # An en dash, or a minus sign, before a charge is its minus.
        (
            "A particle of charge \u20132e-6 C and mass 1e-9 kg moves at 300 m/s in a 0.5 T "
            "field into the page. radius of its path?",
            "turns_clockwise",
        ),
        (
            "A particle of charge \u22122e-6 C and mass 1e-9 kg moves at 300 m/s in a 0.5 T "
            "field into the page. radius of its path?",
            "turns_clockwise",
        ),
        (
            "An electron moves at 3e6 m/s in a uniform 0.2 T magnetic field perpendicular to its velocity and directed into the page.",
            "turns_clockwise",
        ),
        (
            "A proton in a field normal to the motion and pointing out of the page.",
            "turns_clockwise",
        ),
        (
            "An electron has a velocity perpendicular to the magnetic field and directed into the page.",
            None,
        ),
        (
            "A proton in a magnetic field perpendicular to its velocity and its velocity is directed into the page.",
            None,
        ),
        # A sense the question states is the picture's; one its field contradicts, none.
        (
            "A proton moves in a clockwise circle at 2e5 m/s in a 0.5 T magnetic field. What "
            "is the radius of its path?",
            "turns_clockwise",
        ),
        (
            "An electron circles clockwise at 3e6 m/s in a uniform 0.2 T magnetic field. What "
            "is the radius of its path?",
            "turns_clockwise",
        ),
        ("A proton moves clockwise in a 0.5 T magnetic field directed into the page.", None),
        (
            "A proton moves anticlockwise in a 0.5 T magnetic field directed into the page.",
            "turns_anticlockwise",
        ),
    ],
)
def test_turning(text: str, sense: str | None) -> None:
    assert turning(text) == sense


@pytest.mark.parametrize(
    "text, current",
    [
        ("What is the magnetic field 10 cm from a long straight wire carrying 20 A?", 1),
        ("a long straight wire carries 20 A. magnetic field 10 cm away?", 1),
        (
            "A current of 5 A flows into the page through a long straight wire. Find the "
            "magnetic field 2 cm from it.",
            -1,
        ),
    ],
)
def test_a_wire_is_circled_by_its_field(text: str, current: int) -> None:
    (spec,) = _pictures(text)
    assert spec.type == "field" and spec.title_key == "magnetic_field" and spec.field is not None
    assert spec.field.wires[0].current == current
    # Right-hand rule: anticlockwise round a current out of the page, clockwise round one in.
    for arrow in spec.field.arrows:
        turn = arrow.at[0] * arrow.dy - arrow.at[1] * arrow.dx
        assert (turn > 0) is (current > 0)


@pytest.mark.parametrize(
    "text, sense",
    [
        ("a long wire carries 3 a. find b 4 cm away", "current_out_of_page"),
        ("a current flows out of the page", "current_out_of_page"),
        # A page direction said of the field at a point, not the current: no picture.
        ("a wire carries 3 a. the field at p points into the page", None),
        # Review of #3126: a direction tied to its current in a sentence about the field.
        (
            "A long straight wire carries 5 A into the page, find the magnetic field 2 cm away?",
            "current_into_page",
        ),
        (
            "What is the magnetic field 10 cm from a long straight wire carrying 20 A into the "
            "page?",
            "current_into_page",
        ),
        ("A wire with 5 A going into the page. Find the field 3 cm away.", "current_into_page"),
        ("A wire carries 5 A flowing away from you. Find B 3 cm away.", "current_into_page"),
        # A decimal point ends no sentence.
        (
            "A long straight wire carries 2.5 A out of the page. What is the magnetic field "
            "3 cm from the wire?",
            "current_out_of_page",
        ),
        (
            "The magnetic field at 2.5 cm from a long straight wire carrying 3 A points into the "
            "page. Find the current's field.",
            None,
        ),
        # Review of #3126, round 2: a clause whose subject is the field gives no current.
        (
            "A long straight wire carries 20 A. The magnetic field goes into the page at a point "
            "10 cm from the wire. What is its size?",
            None,
        ),
        (
            "The magnetic field at P, 4 cm from a long straight wire carrying 10 A, is into the "
            "page. What is its size?",
            None,
        ),
        ("A long wire carries 20 A, and the magnetic field there goes into the page.", None),
        ("At P, the magnetic field 2 cm from a wire carrying 5 A points into the page.", None),
        ("At 2 cm, the field from a wire carrying 5 A is out of the page.", None),
        ("At P, a current of 5 A is directed into the page.", "current_into_page"),
        # A current running in the page is never seen end-on.
        (
            "A long straight wire carrying 10 A runs along the page from left to right. Find "
            "the magnetic field 5 cm from the wire.",
            None,
        ),
        ("A wire carries 10 A north. Find the magnetic field 5 cm from it.", None),
    ],
)
def test_running(text: str, sense: str | None) -> None:
    assert running(text) == sense


def test_a_long_current_keeps_its_checked_field_and_drops_the_label() -> None:
    """Review of #3126: the current in A is longer than a wire's label; the checked field
    stays, and the picture goes unlabelled."""
    text = (
        "A long straight wire carries 25.5 microamperes. What is the magnetic field 10 cm "
        "from the wire?"
    )
    intent = extract_physics_intent(text)
    assert intent is not None
    result = solve_physics(intent)
    assert result is not None and result.quantities[0].value > 0
    (spec,) = result.simulation_specs
    assert spec.field is not None and spec.field.wires[0].label is None


def test_a_charge_at_rest_keeps_its_radius_and_draws_no_circle() -> None:
    """Review of #3126: v = 0 is a radius of 0, no circle to draw."""
    from app.modules.physics.schemas import PhysicsIntent

    intent = PhysicsIntent(
        kind="magnetism",
        physics_op="charged_particle_radius",
        physics_params={"m": 1.67e-27, "v": 0.0, "Q": 1.6e-19, "b_field": 0.5},
        physics_units={"m": "kg", "v": "m/s", "Q": "C", "b_field": "T"},
        scene_setup="turns_anticlockwise",
    )
    result = solve_physics(intent)
    assert result is not None and result.quantities[0].value == 0
    assert list(result.simulation_specs) == []


def test_no_direction_rides_as_a_value_of_the_law() -> None:
    """Review of #3126: the picture's sense is a scene setup, never a param a count binds."""
    intent = extract_physics_intent(
        "a proton moves at 2e5 m/s at right angles to a 0.5 T magnetic field directed into "
        "the page. what is the radius of its circular path?"
    )
    assert intent is not None and intent.scene_setup == "turns_anticlockwise"
    assert set(intent.physics_params or {}) == {"m", "v", "Q", "b_field"}


@pytest.mark.parametrize("current", ["0 A", "-3 A"])
def test_no_current_or_a_negative_one_keeps_its_field_and_draws_nothing(current: str) -> None:
    """Review of #3126, round 2: no current has no circles, and a negative one runs the
    other way from the sense its words give."""
    intent = extract_physics_intent(
        f"What is the magnetic field 10 cm from a long straight wire carrying {current}?"
    )
    assert intent is not None
    result = solve_physics(intent)
    assert result is not None
    assert list(result.simulation_specs) == []


def test_the_first_circle_leaves_the_label_room() -> None:
    """Review of #3126, round 2: "I = 20 A" and "I = 0.00125 A" sit inside the first circle
    at the phone's smallest scale, so the circle never runs through them."""
    from app.modules.physics.solvers import wire_field

    assert wire_field._fits("I = 20 A") and wire_field._fits("I = 0.00125 A")
    assert not wire_field._fits("I = 1234.5678 mA")
    (spec,) = _pictures("What is the magnetic field 2 cm from a long straight wire carrying 20 A?")
    assert spec.field is not None and spec.field.wires[0].label == "I = 20 A"
    first = spec.field.lines[0][0]
    assert first[0] * wire_field._PX_PER_UNIT > wire_field._LABEL_BOTTOM_PX + 15


@pytest.mark.parametrize(
    "sense,sign",
    [
        ("", 1),
        ("out of the page", 1),
        ("into the page", -1),
        ("directed into the page", -1),
        ("pointing out of the page", 1),
    ],
)
def test_wire_force_uses_the_current_cross_field_direction(sense: str, sign: int) -> None:
    question = (
        f"A straight 0.4 m wire carries 5 A {sense} perpendicular to a uniform 0.3 T magnetic "
        "field. Calculate the force and draw a labelled diagram of the wire, field and force."
    )
    (scene,) = _pictures(question)
    field, force = scene.vectors
    assert field.dx > 0 and field.dy == 0 and field.label == "B = 0.3 T"
    assert force.dx == 0 and force.dy * sign > 0 and force.label == "F = 0.60 N"
    assert field.stage == 0 and force.stage == 1
    assert scene.bodies[0].label == ("⊙ I = 5 A" if sign > 0 else "⊗ I = 5 A")


@pytest.mark.parametrize(
    "condition",
    [
        "at 30 degrees to",
        "horizontally through",
        "in a region with a downward",
        "out of the page in an upward",
    ],
)
def test_wire_force_never_assumes_a_contradictory_projection(condition: str) -> None:
    question = f"A 0.4 m wire carries 5 A {condition} 0.3 T magnetic field. Find the force."
    assert not _pictures(question)


@pytest.mark.parametrize(
    "direction",
    [
        "along the x-axis",
        "parallel to x",
        "up and down",
        "to the left or to the right",
        "not to the left",
        "vertically",
        "normal to the page",
        "perpendicular to the paper",
    ],
)
def test_wire_force_cannot_rotate_a_stated_field(direction: str) -> None:
    question = (
        "A straight 0.4 m wire carries 5 A out of the page perpendicular to a uniform "
        f"0.3 T magnetic field pointing {direction}. Calculate the force and draw a diagram."
    )
    assert not _pictures(question)


@pytest.mark.parametrize(
    "ask",
    [
        "Calculate the magnitude and direction of the force and draw a labelled diagram.",
        "Use the right-hand rule and calculate the magnetic force.",
    ],
)
def test_direction_request_does_not_set_an_orientation(ask: str) -> None:
    question = (
        "A straight 0.4 m wire carries 5 A out of the page perpendicular to a uniform "
        f"0.3 T magnetic field. {ask}"
    )
    (scene,) = _pictures(question)
    assert scene.vectors[0].dx > 0 and scene.vectors[1].dy > 0


@pytest.mark.parametrize(("current", "sign"), [("out of", 1), ("into", -1)])
@pytest.mark.parametrize(
    ("direction", "x", "y"),
    [
        ("up", 0, 1),
        ("down", 0, -1),
        ("north", 0, 1),
        ("to the left", -1, 0),
        ("along y", 0, 1),
        ("along the negative y", 0, -1),
        ("along +x", 1, 0),
        ("in the -x direction", -1, 0),
        ("along the positive y-axis", 0, 1),
    ],
)
def test_wire_force_respects_each_field_axis(
    current: str, sign: int, direction: str, x: int, y: int
) -> None:
    q = (
        f"A straight 0.4 m wire carries 5 A {current} the page perpendicular to a uniform "
        f"0.3 T magnetic field pointing {direction}. Calculate the force and draw a diagram."
    )
    (scene,) = _pictures(q)
    field, force = scene.vectors
    assert (field.dx, field.dy) == (x, y)
    assert (force.dx, force.dy) == (-sign * y, sign * x)
    assert force.label == "F = 0.60 N"
    assert force.anchor == pytest.approx([force.dx * 0.13, force.dy * 0.13])


def test_a_stated_field_does_not_supply_an_unknown_current_sign() -> None:
    assert not _pictures(
        "A straight 0.4 m wire carries 5 A perpendicular to a uniform "
        "0.3 T magnetic field along y. Calculate the force and draw a diagram."
    )


@pytest.mark.parametrize(("field", "sign"), [("out of", 1), ("into", -1)])
@pytest.mark.parametrize(
    ("direction", "x", "y"),
    [("up the page", 0, 1), ("down", 0, -1), ("along +x", 1, 0), ("to the left", -1, 0)],
)
def test_wire_force_with_normal_field(
    field: str, sign: int, direction: str, x: int, y: int
) -> None:
    q = (
        f"A 0.5 m wire carries 4 A {direction} in a uniform 0.2 T magnetic field {field} the page. "
        "Find the force magnitude and direction. Draw and label it."
    )
    (scene,) = _pictures(q)
    assert scene.bodies[0].label == ("⊙" if sign == 1 else "⊗") + " B = 0.2 T"
    current, force = scene.vectors
    assert current.label == "I = 4 A"
    assert (current.dx, current.dy) == (x, y)
    assert force.label == "F = 0.40 N"
    assert (force.dx, force.dy) == (sign * y, -sign * x)
    assert scene.alt and field + " the page" in scene.alt


@pytest.mark.parametrize(
    "direction", ["", "up or down", "vertically", "not up", "along the x-axis"]
)
def test_normal_field_requires_one_signed_current(direction: str) -> None:
    assert not _pictures(
        f"A 0.5 m wire carries 4 A {direction} in a uniform 0.2 T magnetic field into the page. "
        "Find the force magnitude and direction. Draw and label it."
    )


@pytest.mark.parametrize(
    "way",
    [
        "pointing towards the top of the page",
        "toward the bottom of the page",
        "in the +ĵ direction",
        "in the j-hat direction",
        "to the right, towards the top of the page",
    ],
)
def test_a_field_direction_no_reader_takes_draws_no_axes(way: str) -> None:
    """The force is right at 0.60 N, but its picture showed the field to the right, so the
    force up, for a field towards the top of the page (the force points left)."""
    text = f"A 0.4 m wire carries 5 A out of the page in a 0.3 T field {way}. Find the force."
    assert wire_projection(text) is None


@pytest.mark.parametrize(
    "ask",
    [
        "Find the magnitude and direction of the force.",
        "What is the direction of the magnetic force?",
        "Find the force. In which direction does it act?",
        "Find the force and its direction.",
    ],
)
def test_the_direction_a_question_asks_for_states_none(ask: str) -> None:
    text = f"A 0.4 m wire carries 5 A out of the page, perpendicular to a 0.3 T field. {ask}"
    assert wire_projection(text) == ("current_out_of_page", "+x")


def test_a_current_towards_the_top_of_the_page_is_not_seen_end_on() -> None:
    assert running("A wire carries 5 A towards the top of the page. Find B 4 cm away.") is None


def test_a_field_along_an_unsigned_z_axis_has_no_picture() -> None:
    """It was drawn to the right, against the axis the question states."""
    text = "A 0.4 m wire carries 5 A perpendicular to a uniform 0.3 T field {}. Find the force."
    for way in ("along the z-axis", "along z", "parallel to z"):
        assert wire_projection(text.format(way)) is None


@pytest.mark.parametrize(
    ("way", "axis"),
    [("pointing due north", "+y"), ("directed horizontally to the right", "+x")],
)
def test_a_qualified_direction_is_that_direction(way: str, axis: str) -> None:
    text = f"A 0.4 m wire carries 5 A out of the page in a 0.3 T field {way}. Find the force."
    assert wire_projection(text) == ("current_out_of_page", axis)


@pytest.mark.parametrize(
    ("way", "axis"), [("vertically upwards", "+y"), ("horizontally to the right", "+x")]
)
def test_a_qualified_current_direction_still_signs_its_axis(way: str, axis: str) -> None:
    text = (
        f"A 0.5 m wire carries 4 A {way} in a 0.2 T magnetic field into the page. Find the force."
    )
    assert wire_projection(text) == ("field_into_page", axis)


@pytest.mark.parametrize(
    "field",
    [
        "that goes from top to bottom",
        "that runs from left to right",
        "between the poles of a magnet, north pole at the top",
    ],
)
def test_a_field_placed_by_sides_or_poles_draws_no_picture(field: str) -> None:
    """ "North pole at the top" was the heading north: its force arrow pointed backwards."""
    text = f"A 0.4 m wire carries 5 A out of the page in a 0.3 T field {field}. Find the force."
    assert wire_projection(text) is None


@pytest.mark.parametrize(("way", "axis"), [("north to south", "-y"), ("west to east", "+x")])
def test_a_field_from_one_heading_to_its_opposite_points_at_the_second(way: str, axis: str) -> None:
    text = f"A 0.4 m wire carries 5 A out of the page in a 0.3 T field from {way}. Find the force."
    assert wire_projection(text) == ("current_out_of_page", axis)


@pytest.mark.parametrize(
    ("way", "axis"),
    [
        ("antiparallel to the positive y-axis", None),
        ("opposite to the positive y-axis", None),
        ("in the direction of +y", "+y"),
    ],
)
def test_a_reversed_axis_is_never_drawn_as_the_axis_it_names(way: str, axis: str | None) -> None:
    text = (
        "A straight 0.4 m wire carries 5 A out of the page perpendicular to a uniform 0.3 T"
        f" magnetic field {way}. Calculate the force and draw a diagram."
    )
    assert wire_projection(text) == (axis and ("current_out_of_page", axis))


@pytest.mark.parametrize(
    ("way", "sense"), [("entering", "current_into_page"), ("leaving", "current_out_of_page")]
)
def test_a_current_entering_the_page_runs_into_it(way: str, sense: str) -> None:
    text = (
        f"A straight 0.4 m wire carries a current of 5 A {way} the page perpendicular to a"
        " uniform 0.3 T magnetic field. Calculate the force and draw a labelled diagram."
    )
    assert wire_projection(text) == (sense, "+x")
