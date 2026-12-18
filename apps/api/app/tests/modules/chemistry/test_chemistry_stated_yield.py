"""A stated yield is read from its own words only, and taken only where it means what forms.

Review of the stated-yield change: the number was found by scanning back from the yield's
words and took a digit before them ("H2\\nYield: 60%" read 2%), "seventy five percent" read
5%, "a yield of 1%" read 100%, and a stove's efficiency, a theoretical-yield ask and a
product's stated amount were each taken as a yield to apply.
"""

from __future__ import annotations

import pytest

from app.modules.chemistry.block import build_verified_chemistry
from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.extractors.stoichiometry import stated_yield

_H2 = "2H2 + O2 -> 2H2O. 4.0 g of H2 reacts with {}. How many grams of H2O form?"


@pytest.mark.parametrize(
    ("question", "fraction"),
    [
        ("N2 + 3H2 -> 2NH3\n28.0 g N2 with excess H2\nYield: 60%\nWhat mass of NH3 forms?", 0.6),
        ("2H2 + O2 -> 2H2O\nyield = 75%\n4.0 g of H2 reacts. How many grams of H2O?", 0.75),
        (_H2.format("a seventy five percent yield"), 0.75),
        (_H2.format("a seventy-five percent yield"), 0.75),
        (_H2.format("a yield of 1%"), 0.01),
        (_H2.format("a yield of 0.5%"), 0.005),
        (_H2.format("a yield of 3/4"), 0.75),
        (_H2.format("a 75% yield"), 0.75),
        (
            "2H2 + O2 -> 2H2O. If 4.0 g of H2 reacts and the reaction is 85% efficient, how many",
            0.85,
        ),
        (_H2.format("an 85% efficient reaction"), 0.85),
        (_H2.format("a reaction efficiency of 85%"), 0.85),
    ],
)
def test_a_yield_is_read_from_its_own_words(question: str, fraction: float) -> None:
    assert stated_yield(question) == pytest.approx(fraction)


def test_a_yield_on_its_own_line_is_applied() -> None:
    question = "N2 + 3H2 -> 2NH3\n28.0 g N2 with excess H2\nYield: 60%\nWhat mass of NH3 forms?"
    intent = extract_chemistry_intent(question)
    verified = None if intent is None else build_verified_chemistry(intent)
    # 28.0 g N2 = 0.99950 mol -> 1.99900 mol NH3 = 34.04 g, x 0.6 = 20.43 g: 20 g to the
    # two figures of "60%". Read as 2%, it was 0.68 g.
    assert verified is not None and verified.result.answer == "m(NH3) = 20 g"
    assert ("20", "20.43") in verified.result.unrounded


@pytest.mark.parametrize(
    "question",
    [
        # The theoretical yield asks the amount before the yield.
        "2H2 + O2 -> 2H2O. 4.0 g of H2 and 40.0 g of O2 react; the percent yield is 75%. "
        "Identify the limiting reagent and the theoretical yield of H2O.",
        # A stove's efficiency is no reaction yield.
        "CH4 + 2O2 -> CO2 + 2H2O. 16 g of CH4 burns in a 40% efficient stove. "
        "How many grams of CO2 form?",
        # A product's stated amount already formed at that yield.
        "2KClO3 -> 2KCl + 3O2. At 80% yield 14.9 g of KCl forms; how many g of O2 form?",
    ],
)
def test_a_yield_that_means_something_else_declines(question: str) -> None:
    assert extract_chemistry_intent(question) is None


@pytest.mark.parametrize(
    "words",
    [
        "a 62,5% yield",  # a decimal comma: "5%" was read, 1.8 g for 22 g
        "a 75-80% yield",
        "a 75 to 80% yield",
        "a 75%\u201380% yield",
        "a yield of 75 to 80 percent",
    ],
)
def test_a_yield_the_reader_cannot_take_whole_declines(words: str) -> None:
    """Review of #3131: part of a number or a range was read as the yield and checked."""
    assert stated_yield(_H2.format(words)) is None
    assert extract_chemistry_intent(_H2.format(words)) is None


@pytest.mark.parametrize("value", ["1", "0.5"])
def test_a_percent_yield_of_one_or_less_declines(value: str) -> None:
    """ "the percent yield is 0.5": half a percent, or a half? Read as the half, it checked 18 g."""
    question = f"2H2 + O2 -> 2H2O. 4.0 g of H2 reacts. The percent yield is {value}. How many grams of H2O form?"
    assert extract_chemistry_intent(question) is None


def _verified(question: str) -> str | None:
    intent = extract_chemistry_intent(question)
    verified = None if intent is None else build_verified_chemistry(intent)
    return None if verified is None else verified.result.answer


def test_moles_at_a_yield_take_the_yield() -> None:
    """The ratio reader took "2 mol of H2 react with a 75% yield" and checked 2.0 mol of H2O."""
    question = "2H2 + O2 -> 2H2O. 2 mol of H2 react with a 75% yield. How many moles of H2O?"
    assert _verified(question) == "n(H2O) = 1.5 mol"


_SPELLED = (
    "2H2 + O2 -> 2H2O. 4.0 g of H2 and 40.0 g of O2 react. The yield is seventy five percent. "
)


def test_a_spelled_yield_is_taken_by_the_product_and_declined_by_the_leftover() -> None:
    """One reading says a yield is stated, for both readers: the leftover was checked at 75%,
    the product at 100% (review of #3131). 35.744 g x 0.75 = 26.8 g."""
    assert _verified(_SPELLED + "How many grams of H2O form?") == "Limiting reagent = H2; 27 g H2O"
    assert extract_chemistry_intent(_SPELLED + "How much O2 is left over?") is None


def test_a_yield_states_no_leftover() -> None:
    """A percent yield is the product recovered, not the reactant used (Codex review of
    #3131): the leftover declines, and the product's working names none."""
    question = (
        "N2 + 3H2 -> 2NH3. 42.0 g of N2 and 9.0 g of H2 react with a 80% yield. "
        "How much N2 is left over?"
    )
    assert extract_chemistry_intent(question) is None
    asked = question.replace("How much N2 is left over?", "How many grams of NH3 form?")
    intent = extract_chemistry_intent(asked)
    verified = None if intent is None else build_verified_chemistry(intent)
    assert verified is not None
    assert not any("excess" in step or "left" in step for step in verified.result.substitution)
