"""A charge going round in a magnetic field, and the field round a current-carrying wire,
drawn by their solves: "draw the path" after an electron's radius in a field and "show the
field lines around the wire" after a wire's field each drew nothing (physics round,
2026-12-17)."""

from __future__ import annotations

import pytest

from app.modules.physics.catalog.magnetism import current_sense, turning_sense
from app.modules.physics.extract import extract_physics_intent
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
        ("an electron in a 1 t field", 1.0),
        ("a charge of 3 × 10^-6 c in a field into the page", 1.0),
        ("a charge of -3 × 10^-6 c in a field into the page", -1.0),
        # A stated direction with no sign, or both signs, turns no known way.
        ("an ion moves in a field into the page", None),
        ("a proton and an electron in a field into the page", None),
    ],
)
def test_turning_sense(text: str, sense: float | None) -> None:
    assert turning_sense(text) == sense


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
        ("a long wire carries 3 a. find b 4 cm away", 1.0),
        ("a current flows out of the page", 1.0),
        # A page direction said of the field at a point, not the current: no picture.
        ("a wire carries 3 a. the field at p points into the page", None),
    ],
)
def test_current_sense(text: str, sense: float | None) -> None:
    assert current_sense(text) == sense
