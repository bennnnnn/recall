"""An equation's coefficients asked for are its balance asked for, in the plural too.

Live chat (2026-12-09): a lesson's "Try Fe + O2 -> Fe2O3 and tell me your coefficients" was
no chemistry question, the gate and the balance reader taking "coefficient" alone.
"""

from __future__ import annotations

import pytest

from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.request import is_chemistry_question


@pytest.mark.parametrize(
    "question",
    [
        "Try Fe + O2 -> Fe2O3 and tell me your coefficients",
        "What are the coefficients for Al + O2 -> Al2O3?",
        "Find the coefficient of O2 in CH4 + O2 -> CO2 + H2O",
        "balence Na + Cl2 -> NaCl",
    ],
)
def test_coefficients_asked_are_a_balance(question: str) -> None:
    assert is_chemistry_question(question)
    intent = extract_chemistry_intent(question)
    assert intent is not None and intent.chemistry_op == "balance"


@pytest.mark.parametrize(
    "text",
    [
        # No equation: a coefficient of friction or of a polynomial is no balance.
        "the coefficients of x^2 + 3x + 2 are 1, 3 and 2",
        "what is the coefficient of friction if the block slides at constant speed",
    ],
)
def test_coefficients_without_an_equation_are_no_balance(text: str) -> None:
    intent = extract_chemistry_intent(text)
    assert intent is None or intent.chemistry_op != "balance"


@pytest.mark.parametrize(
    "question",
    [
        # Coefficients used, not asked: the amount or K is the ask (review of #2976).
        "Using the coefficients of 2H2 + O2 -> 2H2O, how many moles of H2O form from 4.0 mol H2?",
        "N2 + 3H2 <-> 2NH3, use the coefficients as exponents: find Kc if [N2] = 0.5 M, "
        "[H2] = 0.2 M and [NH3] = 0.1 M",
    ],
)
def test_coefficients_used_for_another_ask_are_no_balance(question: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None and intent.chemistry_op != "balance"
