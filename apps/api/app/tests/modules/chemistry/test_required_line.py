"""The Required line names the quantity asked: "how many grams of water" asks its mass."""

from __future__ import annotations

import pytest

from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.solvers.mass_stoichiometry import solve_mass_stoichiometry


@pytest.mark.parametrize(
    ("question", "required"),
    [
        (
            "how many grams of water do you get from 4.0 g of hydrogen gas reacting with "
            "enough oxygen",
            "Mass of H2O",
        ),
        (
            "How many moles of water form from 4.0 g of hydrogen gas reacting with oxygen?",
            "Amount of H2O",
        ),
    ],
)
def test_the_required_line_names_what_is_asked(question: str, required: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None
    assert solve_mass_stoichiometry(intent).find == required
