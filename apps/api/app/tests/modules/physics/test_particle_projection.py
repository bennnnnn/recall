"""Check the force and its picture against q(v cross B)."""

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.page_sense import particle_projection
from app.modules.physics.solver import solve_physics


@pytest.mark.parametrize(
    ("particle", "sign"), [("An electron", -1), ("A proton", 1), ("A charge of -2 μC", -1)]
)
@pytest.mark.parametrize(("field", "z"), [("into", -1), ("out of", 1)])
@pytest.mark.parametrize(
    ("direction", "x", "y"), [("east", 1, 0), ("north", 0, 1), ("west", -1, 0), ("south", 0, -1)]
)
def test_particle_diagram(
    particle: str, sign: int, field: str, z: int, direction: str, x: int, y: int
) -> None:
    text = f"{particle} moves {direction} at 500 m/s in a 0.4 T magnetic field pointing {field} the page. Find the magnetic force and draw its direction."
    intent = extract_physics_intent(text)
    assert intent
    result = solve_physics(intent)
    assert result.quantities[0].value > 0
    assert result.simulation_specs
    (scene,) = result.simulation_specs
    assert scene.bodies[0].label and ("⊙" if z > 0 else "⊗") in scene.bodies[0].label
    velocity, force = scene.vectors
    assert (velocity.dx, velocity.dy) == (x, y)
    assert (force.dx, force.dy) == (sign * y * z, -sign * x * z)
    assert (force.stage, velocity.stage) == (1, 0)
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_fence
    assert result.quantities[0].detail and result.quantities[0].detail in (
        block.canonical_answer or ""
    )


@pytest.mark.parametrize(
    "text",
    [
        "An electron moves at 500 m/s in a magnetic field into the page.",
        "A proton moves east. The magnetic field is perpendicular to the page.",
        "A proton moves east and then north in a magnetic field into the page.",
        "A proton moves east in a magnetic field that does not point into the page.",
        "A proton moves into the page in a magnetic field pointing east.",
        "A proton moves at 500 m/s in a magnetic field into the page. Is the force east?",
        "A proton and an electron move east in a field out of the page.",
        "A proton moves east in a field pointing into and out of the page.",
    ],
)
def test_no_assumed_or_conflicting_directions(text: str) -> None:
    assert particle_projection(text) is None


@pytest.mark.parametrize(
    ("origin", "axis"), [("east", "-x"), ("west", "+x"), ("south", "+y"), ("north", "-y")]
)
def test_origin_is_opposite_to_motion(origin: str, axis: str) -> None:
    q = f"A proton moves from the {origin} at 500 m/s in a 0.4 T magnetic field into the page."
    assert particle_projection(q) == ("field_into_page", axis, 1)


@pytest.mark.parametrize("direction", ["into and out of", "out of or into"])
def test_wire_requires_one_field_direction(direction: str) -> None:
    q = f"A 0.5 m wire carries 4 A north in a 0.2 T magnetic field pointing {direction} the page. Find the force."
    intent = extract_physics_intent(q)
    assert intent
    assert not solve_physics(intent).simulation_specs


@pytest.mark.parametrize(
    "carrier", ["A particle of charge 2e-6 C moves at 500 m/s", "A 0.5 m wire carries 4 A"]
)
@pytest.mark.parametrize("orientation", ["parallel to", "antiparallel to", "along"])
def test_no_force_along_field(carrier: str, orientation: str) -> None:
    q = f"{carrier} {orientation} a 0.4 T magnetic field. Find the magnetic force."
    intent = extract_physics_intent(q)
    assert intent
    result = solve_physics(intent)
    assert result.quantities[0].value == 0
    assert not result.simulation_specs
    assert "perpendicular" not in (result.quantities[0].detail or "")
