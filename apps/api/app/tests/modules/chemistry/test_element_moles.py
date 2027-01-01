"""A mass of a single element reaches the same calculation as a compound."""

import pytest

from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.request import is_chemistry_question
from app.modules.chemistry.solvers import solve_chemistry
from app.services.subjects.dispatch import detect_subject


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("How many moles are in 48.0 g of Mg?", "1.97 mol"),
        ("Calculate the moles in 112.0 grams of Fe.", "2.006 mol"),
        ("How many moles in 128.0g Cu?", "2.014 mol"),
        ("Find moles from 26.0 g of C", "2.16 mol"),
        ("Calculate the number of moles in 48.0 g of Mg.", "1.97 mol"),
        ("What is the number of moles in 48.0 g of Mg?", "1.97 mol"),
    ],
)
def test_element_mass_reaches_the_solver(question: str, answer: str) -> None:
    assert detect_subject(question) == "chemistry"
    intent = extract_chemistry_intent(question)
    assert intent is not None
    assert intent.chemistry_op == "mass_to_moles"
    assert solve_chemistry(intent).answer_value == answer


@pytest.mark.parametrize(
    "question",
    [
        "How many moles are in my garden?",
        "How many moles in 48 g of mg?",
        "How many moles in 1e-500 g of Mg?",
        "How many moles in 48 g of Xx?",
        "How many moles in 48 g of C_x?",
        "How many moles in 48 g of C plus 2 g of Fe?",
        "Translate 'How many moles in 48 g of Mg?'",
    ],
)
def test_only_a_complete_supported_sample_adds_a_cue(question: str) -> None:
    assert not is_chemistry_question(question)
