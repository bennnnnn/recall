"""A limiting-reagent practice card: its question read and its right option named.

Live chat (2026-12-09): a card asked "A welder burns 12.0 g of methane (CH₄) in 48.0 g of
oxygen (O₂) to make carbon dioxide and water: CH₄ + 2O₂ → CO₂ + 2H₂O. Which reactant is
limiting, and what mass of water forms?" and keyed "O₂ is limiting; 27.0 g H₂O", its own
working having found CH₄'s 0.7477 reaction units the smaller. The server read no amount of
"methane (CH₄)", its product list ran on past the colon into the equation, and no option was
read as a limiting reagent, so the wrong key stood.
"""

from __future__ import annotations

import pytest

from app.modules.chemistry.block import VerifiedChemistry, build_verified_chemistry
from app.modules.chemistry.card_options import option_holding
from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.extractors.parsing import amounts_stated
from app.services.solving import SEVERAL_HOLD

_EQUATION = "CH4 + 2O2 -> CO2 + 2H2O. Which reactant is limiting, and what mass of water forms?"
_CARD = (
    "A welder burns 12.0 g of methane (CH₄) in 48.0 g of oxygen (O₂) to make carbon dioxide "
    "and water: CH₄ + 2O₂ → CO₂ + 2H₂O. Which reactant is limiting, and what mass of water forms?"
)


def _solved(question: str) -> VerifiedChemistry:
    intent = extract_chemistry_intent(question)
    assert intent is not None
    verified = build_verified_chemistry(intent)
    assert verified is not None
    return verified


@pytest.mark.parametrize(
    ("text", "amounts"),
    [
        ("12.0 g of methane (CH4) burns", [("CH4", 12.0)]),
        ("5.85 g of sodium chloride (NaCl) and 2.0 mol of oxygen gas (O2)", [("NaCl", 5.85)]),
        # A formula first, its name after, read as before.
        ("12.0 g of CH4 (methane)", [("CH4", 12.0)]),
        # A bracket that holds no formula is no substance.
        ("12.0 g of sample (dry) and 4.0 g of H2", [("H2", 4.0)]),
        # A formula's own group, and a name's oxidation state (review of #2976).
        ("7.4 g of Ca(OH)2 reacts with 7.3 g of HCl", [("Ca(OH)2", 7.4), ("HCl", 7.3)]),
        ("9.5 g of Pb(NO3)2", [("Pb(NO3)2", 9.5)]),
        # Words that are not the formula's school name name another substance (review).
        ("10.0 g of zinc with acid (HCl)", []),
        ("2.4 g of magnesium in oxygen (O2)", []),
        ("48.0 g of oxygen (O2)", [("O2", 48.0)]),
    ],
)
def test_an_amount_of_a_substance_named_with_its_formula(
    text: str, amounts: list[tuple[str, float]]
) -> None:
    assert amounts_stated(text, "g") == amounts


@pytest.mark.parametrize(
    "question",
    [
        _CARD,
        f"12.0 g of methane (CH4) burns in 48.0 g of oxygen (O2): {_EQUATION}",
        # A colon ends the list of what it makes; the equation after it is no product.
        f"12.0 g of CH4 burns in 48.0 g of O2 to make water: {_EQUATION}",
        f"12.0 g of CH4 burns in 48.0 g of O2 to make carbon dioxide and water: {_EQUATION}",
    ],
)
def test_the_card_question_is_solved(question: str) -> None:
    assert _solved(question).canonical_answer == "Limiting reagent = CH4; 27.0 g H2O"


_OPTIONS = (
    "O₂ is limiting; 27.0 g H₂O",
    "CH₄ is limiting; 27.0 g H₂O",
    "CH₄ is limiting; 13.5 g H₂O",
    "O₂ is limiting; 54.0 g H₂O",
)


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        # Only B names CH4 with the yield; A shares the yield, C names CH4 with another.
        (_OPTIONS, 1),
        # Rounded as the card likes.
        (("O₂; 26.95 g", "CH₄; 26.95 g"), 1),
        # The yield in its unit: 27.0 mol and 27.0 mg are no 27.0 g (review of #2976).
        (("CH₄ is limiting; 27.0 g H₂O", "CH₄ is limiting; 27.0 mol H₂O", "CH₄; 27.0 mg"), 0),
        # The reactant alone, asked which limits.
        (("CH₄", "O₂"), 0),
        # Two options say the answer: the card has two right ones.
        (("CH₄ is limiting; 27.0 g H₂O", "CH₄ limits; 27 g of water"), SEVERAL_HOLD),
        # One naming both reactants says neither.
        (("CH₄ and O₂ both; 27.0 g", "O₂; 27.0 g"), None),
    ],
)
def test_the_option_naming_the_limiting_reactant_and_its_yield(
    options: tuple[str, ...], expected: int | None
) -> None:
    assert option_holding(_solved(_CARD), _CARD, options) == expected


def test_a_tie_is_never_read() -> None:
    question = (
        "Find the limiting reagent and moles of HCl from 1 mol H2 and 1 mol Cl2 in H2 + Cl2 -> 2HCl"
    )
    assert option_holding(_solved(question), question, ("H₂; 2.0 mol", "Cl₂; 2.0 mol")) is None


def test_a_card_asking_the_reactant_in_excess_is_never_read() -> None:
    # Its right option names the other reactant (review of #2976).
    question = _CARD.replace("Which reactant is limiting", "Which reactant is in excess")
    options = ("O₂ is in excess; 27.0 g H₂O", "CH₄ is in excess; 27.0 g H₂O")
    assert option_holding(_solved(_CARD), question, options) is None
    assert option_holding(_solved(_CARD), _CARD, ("O₂ is left over", "CH₄")) is None


def test_a_limiting_question_with_a_bracketed_formula_still_solves() -> None:
    question = (
        "Ca(OH)2 + 2HCl -> CaCl2 + 2H2O. 7.4 g of Ca(OH)2 reacts with 7.3 g of HCl. Which is "
        "limiting, and how many grams of CaCl2 form?"
    )
    assert (_solved(question).canonical_answer or "").startswith("Limiting reagent = ")
