"""Use the same signed pair in the checked answer and on the diagram."""

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.solver import solve_physics


@pytest.mark.parametrize(
    ("pair", "signs"),
    [
        ("Charges of +2 μC and −3 μC", (1, -1)),
        ("Charges of -2 μC and +3 μC", (-1, 1)),
        ("A positive charge of 2 μC and a negative charge of 3 μC", (1, -1)),
        ("Two negative charges of 2 μC and 3 μC", (-1, -1)),
        ("Charges of +2 μC and +3 μC", (1, 1)),
    ],
)
def test_pair_from_stated_measurements(pair: str, signs: tuple[int, int]) -> None:
    q = f"{pair} are separated by 0.30 m in vacuum. Take k = 9 × 10^9 N m²/C². Find the force on each and draw force arrows."
    intent = extract_physics_intent(q)
    assert intent and intent.physics_op == "electric_force"
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == "0.60 N"
    result = solve_physics(intent)
    assert result.simulation_specs
    (scene,) = result.simulation_specs
    for body, sign in zip(scene.bodies, signs, strict=True):
        assert body.label and body.label.startswith("+" if sign > 0 else "−")
    left, right, _ = scene.vectors
    assert left.dx == -right.dx
    assert (left.dx > 0) == (signs[0] != signs[1])


@pytest.mark.parametrize("pair", ["Charges of 2 μC", "Charges of +2 μC, +3 μC and -4 μC"])
def test_no_partial_pair(pair: str) -> None:
    intent = extract_physics_intent(
        f"{pair} are 20 cm apart. Find the force on each and draw arrows."
    )
    assert intent is None or intent.physics_op != "electric_force"


def test_zero_charge_does_not_draw_attraction() -> None:
    intent = extract_physics_intent("Two charges of 0 μC and 4 μC are 30 cm apart. Find the force.")
    assert intent
    result = solve_physics(intent)
    assert result.quantities[0].value == 0
    assert not result.simulation_specs


@pytest.mark.parametrize(
    "pair",
    [
        "-2 μC (negative) and +3 μC (positive)",
        "2 μC (negative) and 3 μC (positive)",
        "2 μC negative and 3 μC positive",
    ],
)
def test_charge_signs_belong_to_their_own_measurement(pair: str) -> None:
    question = (
        f"Two point charges of {pair} are separated by 0.30 m. Find the electric potential energy."
    )
    intent = extract_physics_intent(question)
    assert intent and intent.physics_params
    assert intent.physics_params["q1"] < 0 < intent.physics_params["q2"]
    assert solve_physics(intent).quantities[0].value < 0


@pytest.mark.parametrize(
    "material",
    [
        "in a medium of relative permittivity 4",
        "in a dielectric",
        "immersed in oil",
        "with ε_r = 4",
    ],
)
@pytest.mark.parametrize("ask", ["force between them", "electric potential energy"])
def test_non_vacuum_pair_is_not_certified(material: str, ask: str) -> None:
    question = (
        f"Spheres carrying +2 μC and +3 μC are separated by 0.30 m {material}. Find the {ask}."
    )
    assert extract_physics_intent(question) is None


def test_medium_also_excludes_catalog_field() -> None:
    q = "A point charge of 2 μC is immersed in oil. Find the electric field strength at a distance of 0.30 m from it."
    assert extract_physics_intent(q) is None


def test_insulating_bodies_do_not_set_the_medium() -> None:
    q = "Two small insulating spheres with charges +2 μC and +3 μC are separated by 0.30 m in vacuum. Find the electric force."
    intent = extract_physics_intent(q)
    assert intent and intent.physics_op == "electric_force"


def test_named_interaction_wins_over_carried_charges() -> None:
    q = "A 1 kg sphere carrying +2 μC and a 2 kg sphere carrying +3 μC are separated by 0.30 m. Find the gravitational force between them."
    intent = extract_physics_intent(q)
    assert intent and "grav" in (intent.physics_op or "")
    assert solve_physics(intent).quantities[0].value == pytest.approx(1.483e-9, rel=0.002)
