"""A student's explicit molar mass must agree with the given, working and answer."""

import pytest

from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.solvers import solve_chemistry


@pytest.mark.parametrize(
    ("question", "mass", "value"),
    [
        ("How many moles are in 48.0 g of Mg? Use a molar mass of 24 g/mol.", "24", "2.0 mol"),
        ("How many moles are in 180.0 g of water? (M = 18.0 g/mol)", "18.0", "10.0 mol"),
        ("How many moles are in 117.0 g of NaCl? Use M = 58.50 g/mol.", "58.50", "2.000 mol"),
        ("Find the mass of 2.00 mol of Mg (M = 24.0 g/mol)", "24.0", "48.0 g"),
    ],
)
def test_given_molar_mass_is_used(question: str, mass: str, value: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None
    result = solve_chemistry(intent)
    assert result.answer_value == value
    assert f"M({intent.formula}) = {mass} g/mol" in result.given
    assert any(f"{mass} g/mol" in row for row in result.substitution)


@pytest.mark.parametrize(
    "extra",
    [
        "Use a molar mass of 0 g/mol.",
        "Use M = -4 g/mol.",
        "Do not use M = 23 g/mol.",
        "Use M = 24 g/mol. Use M = 25 g/mol.",
        "Use M = 1e500 g/mol.",
        "Use the mass of Na, M = 23 g/mol.",
        "Use a molar mass of 0.024 kg/mol.",
        "Use M = 24 g/mol or M = 25 g/mol.",
        "Use M = 24 g/mol. How much gas is produced?",
        "Use a molar mass of 24 g/L.",
        "Use a molar mass of 24 g/mol for Na.",
    ],
)
def test_unclear_molar_mass_never_gets_a_table_value(extra: str) -> None:
    assert extract_chemistry_intent(f"How many moles are in 48.0 g of Mg? {extra}") is None
