"""A stated carrier charge is retained through the force solver and its diagram."""

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.solver import solve_physics


@pytest.mark.parametrize(
    ("particle", "label", "field", "sign"),
    [
        ("electron", "e = 1.6 × 10^-19 C", "out of", -1),
        ("proton", "q = 1.6e-19 C", "into", 1),
    ],
)
def test_measured_charge_is_a_force_input(particle: str, label: str, field: str, sign: int) -> None:
    q = f"An {particle} moves right at 3 × 10^6 m/s in a 0.2 T field {field} the page. Use {label}. Find the magnetic force and draw its direction."
    intent = extract_physics_intent(q)
    assert intent and intent.physics_op == "magnetic_force_charge" and intent.particle_sign == sign
    result = solve_physics(intent)
    assert result.quantities[0].value == pytest.approx(9.6e-14, abs=1e-25)
    assert result.simulation_specs and result.simulation_specs[0].type == "free_body"


@pytest.mark.parametrize("term", ["q = 3*x", "e = 2 C + 1 C", "q = 2 C, q = 3 C"])
def test_algebra_and_conflicting_assignments_still_decline(term: str) -> None:
    q = f"An electron moves right at 4 m/s in a field of 0.2 T out of the page. Given {term}. Find the magnetic force."
    assert extract_physics_intent(q) is None


@pytest.mark.parametrize(
    "q",
    [
        "A particle has 2 * q = 4 C and moves right at 3 m/s in a 0.2 T magnetic field out of the"
        " page. Find the magnetic force.",
        "An alpha particle moves right at 3e6 m/s in a 0.2 T magnetic field out of the page."
        " Use e = 1.6e-19 C. Find the magnetic force.",
        "A particle of charge 3 e moves right at 3e6 m/s in a 0.2 T magnetic field out of the page."
        " Use e = 1.6e-19 C. Find the magnetic force.",
    ],
)
def test_a_label_that_is_not_the_carrier_s_charge_declines(q: str) -> None:
    """An alpha particle carries 2e: its force is 1.92e-13 N, never 9.6e-14 N."""
    assert extract_physics_intent(q) is None


@pytest.mark.parametrize("times", ["\u00d7", "\u00b7", "\u22c5", "x", "X"])
def test_a_multiple_of_q_is_no_labelled_charge(times: str) -> None:
    """2q = 4 C is a charge of 2 C: reading 4 C doubles the force."""
    text = (
        f"A particle has 2 {times} q = 4 C and moves right at 3 m/s in a 0.2 T magnetic field out"
        " of the page. Find the magnetic force."
    )
    assert extract_physics_intent(text) is None
