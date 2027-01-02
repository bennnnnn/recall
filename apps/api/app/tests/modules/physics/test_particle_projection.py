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


@pytest.mark.parametrize(
    ("carrier", "expected"),
    [
        ("A particle of charge 2 C moves east at 10 m/s", 8.0),
        ("A 0.5 m wire carries 4 A north", 0.8),
    ],
)
def test_question_about_force_is_not_a_carrier_angle(carrier: str, expected: float) -> None:
    q = f"{carrier} in a 0.4 T magnetic field into the page. Calculate the magnetic force and say whether it is parallel to the field."
    intent = extract_physics_intent(q)
    assert intent and intent.physics_params and "angle" not in intent.physics_params
    assert solve_physics(intent).quantities[0].value == pytest.approx(expected)


@pytest.mark.parametrize(
    ("carrier", "expected"),
    [("A particle of charge 2 C moves at 10 m/s", 4.0), ("A 0.5 m wire carries 4 A", 0.4)],
)
def test_force_uses_included_angle_throughout(carrier: str, expected: float) -> None:
    q = f"{carrier} at -30 degrees to a 0.4 T magnetic field. Find the magnetic force."
    intent = extract_physics_intent(q)
    assert intent and intent.physics_params and intent.physics_params["angle"] == 30
    result = solve_physics(intent)
    assert result.quantities[0].value == pytest.approx(expected)
    assert "30" in result.substitutions[0] and "-30" not in result.substitutions[0]


@pytest.mark.parametrize(
    "carrier", ["a particle of charge 2 C moves at 10 m/s", "a 0.5 m wire carries a current of 4 A"]
)
def test_a_conditional_setup_states_the_carrier_angle(carrier: str) -> None:
    q = f"If {carrier} parallel to a 0.4 T magnetic field, what is the magnetic force?"
    intent = extract_physics_intent(q)
    assert intent
    assert solve_physics(intent).quantities[0].value == 0


@pytest.mark.parametrize(
    "q",
    [
        "A 0.5 m wire carries 4 A in a 0.4 T magnetic field. What is the magnetic force if the "
        "current is parallel to the field?",
        "A 0.5 m wire carries 4 A in a 0.4 T magnetic field. What is the magnetic force if the "
        "wire is parallel to the field?",
        "A charge of 2 C moves at 10 m/s in a 0.4 T magnetic field. What would the magnetic force "
        "be if it moved along the field?",
    ],
)
def test_a_supposed_direction_is_never_solved_as_perpendicular(q: str) -> None:
    """Parallel to the field the force is 0; the full qvB or BIL was certified."""
    assert extract_physics_intent(q) is None


@pytest.mark.parametrize(
    "carrier", ["A charge of 2 C moves at 10 m/s", "A 0.5 m wire carries a current of 4 A"]
)
@pytest.mark.parametrize(
    "heading",
    ["30 degrees north of east", "30° above the horizontal", "30 degrees from the x-axis"],
)
def test_a_heading_is_no_angle_to_the_field(carrier: str, heading: str) -> None:
    """The motion is in the page and the field into it: F = qvB, never qvB sin 30°."""
    q = f"{carrier} at {heading} in a 0.4 T magnetic field into the page. Find the magnetic force."
    assert extract_physics_intent(q) is None


@pytest.mark.parametrize(
    "way", ["toward the top of the page", "right, towards the top of the page"]
)
def test_a_heading_no_reader_takes_draws_no_axes(way: str) -> None:
    text = f"A proton moves at 2e5 m/s {way} in a 0.5 T field directed into the page. Find F."
    assert particle_projection(text) is None


@pytest.mark.parametrize(
    ("way", "said"),
    [("east", "toward the bottom of the page"), ("west", "toward the top of the page")],
)
def test_the_card_says_the_direction_on_the_page(way: str, said: str) -> None:
    """An electron going east with the field into the page is pushed south: a bare "down" on
    the card reads as toward the ground (review of #3438)."""
    q = f"An electron moves {way} at 500 m/s in a 0.4 T magnetic field into the page. Find F."
    intent = extract_physics_intent(q)
    assert intent
    assert solve_physics(intent).quantities[0].detail == said


def test_a_question_about_the_angle_never_sets_it() -> None:
    q = (
        "A charge of 2 C moves east at 10 m/s in a 0.4 T magnetic field into the page."
        " Is its velocity parallel to the field? Find the magnetic force."
    )
    intent = extract_physics_intent(q)
    assert intent is None or solve_physics(intent).quantities[0].value == pytest.approx(8)


def test_a_signed_velocity_gives_a_positive_force() -> None:
    q = (
        "An electron of charge -1.6e-19 C has velocity -500 m/s along the x-axis in a 0.4 T"
        " magnetic field into the page. Find the magnetic force."
    )
    intent = extract_physics_intent(q)
    assert intent
    result = solve_physics(intent)
    assert result.quantities[0].value == pytest.approx(3.2e-17)
    assert "-500" not in result.answer and not result.simulation_specs


@pytest.mark.parametrize(
    "setup",
    [
        "A charge of 2 C moves at 10 m/s in a 0.4 T magnetic field parallel to its velocity.",
        "A charge of 2 C moves at 10 m/s in a 0.4 T magnetic field. The field is parallel to its"
        " direction of motion.",
        "A charge of 2 C moving at 10 m/s enters a 0.4 T magnetic field parallel to the field"
        " lines.",
        "A 2 m wire carries 5 A in a 0.4 T magnetic field parallel to the wire.",
        "A 2 m wire carries 5 A in a 0.4 T magnetic field directed along the wire.",
    ],
)
def test_a_field_along_the_carrier_is_never_answered_at_a_right_angle(setup: str) -> None:
    """The force is zero there, never qvB or BIL."""
    assert extract_physics_intent(f"{setup} Find the magnetic force.") is None


def test_due_east_is_east() -> None:
    text = "A proton moves {} at 500 m/s in a 0.4 T magnetic field pointing into the page."
    assert particle_projection(text.format("due east")) == particle_projection(text.format("east"))
    assert particle_projection(text.format("due east"))
