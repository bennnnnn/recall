"""An operation answers a chemistry question only when what it finds is what is asked.

QA, 2026-12-17: "A solution changes from pH 5 to pH 3. By what factor does its [H+] change?"
got a verified [H+] = 1.0e-5 mol/L (one value, not the factor of 100), and "For the
balanced equation 2 H2 + O2 -> 2 H2O, how many moles of oxygen gas are required for 0.600 mol
H2?" got the equation balanced again (it asks 0.300 mol O2).
"""

from __future__ import annotations

import pytest

from app.modules.chemistry.comparison_ask import asks_a_comparison
from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.solvers.solver import solve_chemistry


@pytest.mark.parametrize(
    "question",
    [
        "A solution changes from pH 5 to pH 3. By what factor does its hydrogen ion "
        "concentration change?",
        "The pH drops from 6 to 4. By how many times does [H+] increase?",
        "The pH of a solution falls from pH 6 to pH 4. What happens to [H+]?",
        "Solution A has pH 2 and solution B has pH 4. Which has the higher [H+] and what is it?",
        "A solution has [H+] = 1e-3 M and another has [H+] = 1e-5 M. What is the pH of each?",
        "What is the ratio of [H+] in a solution of pH 3 to [H+] at pH 5?",
        "How many-fold does the hydrogen ion concentration rise when pH 7 becomes pH 4?",
    ],
)
def test_a_comparison_of_two_values_is_never_one_value(question: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is None or intent.chemistry_op not in {"h_from_ph", "ph_from_h"}


@pytest.mark.parametrize(
    ("question", "operation"),
    [
        ("What is [H+] of a solution with pH 5?", "h_from_ph"),
        ("The pH is 4. What is [H+]?", "h_from_ph"),
        ("What is the hydrogen ion concentration at pH 4 and 25 °C?", "h_from_ph"),
        ("What is the pH if [H+] = 1e-3 M?", "ph_from_h"),
        ("If the pOH = 3, what is the pH?", "ph_from_poh"),
        # A ratio asked of an operation whose answer is a ratio.
        ("How many times faster does H2 effuse than O2?", "graham_ratio"),
        ("What is the ratio of the effusion rates of He and CH4?", "graham_ratio"),
        # A ratio used, not asked.
        (
            "Using the mole ratio, how many moles of H2O form from 4.0 mol H2 in 2H2 + O2 -> 2H2O?",
            "stoichiometry",
        ),
    ],
)
def test_one_value_asked_is_still_answered(question: str, operation: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None and intent.chemistry_op == operation


@pytest.mark.parametrize(
    ("text", "compares"),
    [
        ("By what factor does the rate change?", True),
        ("How many times larger is [H+]?", True),
        ("What is the ratio of the two rates?", True),
        ("Find the rate ratio of He to Ne.", True),
        ("Using the mole ratio, how many moles of water form?", False),
        ("What is the van 't Hoff factor of NaCl?", False),
        ("What is [H+] at pH 5?", False),
    ],
)
def test_asks_a_comparison(text: str, compares: bool) -> None:
    assert asks_a_comparison(text) is compares


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        (
            "For the balanced equation 2 H₂ + O₂ → 2 H₂O, how many moles of oxygen gas are "
            "required for 0.600 mol H₂? Give three significant figures.",
            "n(O2) = 0.300 mol",
        ),
        (
            "Given the balanced equation 2 H2 + O2 -> 2 H2O, how many moles of O2 react with "
            "0.600 mol H2?",
            "n(O2) = 0.300 mol",
        ),
        # The asked unit as its symbol ("how many mol O2"): O2 asked, not the sole product.
        (
            "For 2 H₂ + O₂ → 2 H₂O, how many mol O₂ are needed to react with 0.600 mol H₂?",
            "n(O2) = 0.300 mol",
        ),
        (
            "How many g of H2O form from 2.0 mol H2 in 2H2 + O2 -> 2H2O?",
            "m(H2O) = 36 g",
        ),
        # The asked substance named in words, not as a formula: not the sole product.
        (
            "How many moles of oxygen are needed to react with 0.600 mol H2? 2H2 + O2 -> 2H2O",
            "n(O2) = 0.300 mol",
        ),
        (
            "How many moles of nitrogen gas react with 6.0 mol H2 in N2 + 3H2 -> 2NH3?",
            "n(N2) = 2.0 mol",
        ),
        (
            "How many moles of water form from 0.600 mol H2 in 2 H2 + O2 -> 2 H2O?",
            "n(H2O) = 0.600 mol H2O",
        ),
    ],
)
def test_a_balanced_equation_used_answers_the_amount_asked(question: str, answer: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None and intent.chemistry_op != "balance"
    assert solve_chemistry(intent).answer == answer


@pytest.mark.parametrize(
    "question",
    [
        "Balance H2 + O2 -> H2O",
        "What is the balanced equation for H2 + O2 -> H2O?",
        "Balance the equation Fe + O2 -> Fe2O3 and give the coefficients",
        "Write the balanced equation: Al + O2 -> Al2O3",
        "balancing Na + Cl2 -> NaCl please",
    ],
)
def test_a_balance_asked_still_balances(question: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None and intent.chemistry_op == "balance"


# Review of #3109.


@pytest.mark.parametrize(
    "question",
    [
        # The solution changed after its pH: the asked [H+] is the new solution's.
        "A solution has pH 3. It is diluted 100-fold. What is the new [H+]?",
        "A solution of pH 3 is diluted 100-fold. What is the new [H+]?",
        "A solution has pH 2. Water is added until its volume doubles. What is [H+] now?",
        "A solution has [H+] = 1e-3 M. It is diluted tenfold. What is the pH after dilution?",
        "A solution has pH 4. After mixing it with an equal volume of water, what is [H+]?",
        "A solution has pH 3. It is neutralised with NaOH. What is the final pH?",
    ],
)
def test_a_solution_changed_after_its_ph_is_no_conversion(question: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is None or intent.chemistry_op not in {
        "h_from_ph",
        "ph_from_h",
        "poh_from_oh",
        "ph_from_poh",
    }


@pytest.mark.parametrize(
    ("question", "operation", "answer"),
    [
        # A pH stated as a fact of the scale is no second value of this solution.
        (
            "What is [H+] at pH 3? Remember pH 7 is neutral.",
            "h_from_ph",
            "[H+] = 0.0010 mol/L",
        ),
        ("A neutral solution has pH 7. What is [H+]?", "h_from_ph", "[H+] = 1.0 × 10^-7 mol/L"),
        # Its pH stated after the change is the one asked about.
        (
            "After dilution the pH is 4. What is [H+]?",
            "h_from_ph",
            "[H+] = 1.0 × 10^-4 mol/L",
        ),
        # The balanced equation asked for: a balance, its amounts a given.
        (
            "Give the balanced equation for burning 2 moles of methane: CH4 + O2 -> CO2 + H2O",
            "balance",
            None,
        ),
        (
            "Write the balanced equation for 3.0 g of Mg burning: Mg + O2 -> MgO",
            "balance",
            None,
        ),
        # An operation's own ratio, asked by its name.
        (
            "What is the Rf ratio if the spot travels 3.0 cm and the solvent front 6.0 cm?",
            "chromatography_rf",
            None,
        ),
        # The asked substance named in words, the equation writing its state.
        (
            "How many grams of water form from 2.0 mol H2? 2H2(g) + O2(g) -> 2H2O(l)",
            "mass_stoichiometry",
            "m(H2O(l)) = 36 g",
        ),
    ],
)
def test_review_look_alikes_are_answered(question: str, operation: str, answer: str | None) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None and intent.chemistry_op == operation
    if answer is not None:
        assert solve_chemistry(intent).answer == answer


# Review of #3109, round 2: "then" and "final" change no solution, and a unit in capitals is
# no second value.


@pytest.mark.parametrize(
    ("question", "operation"),
    [
        ("If the pH is 4, then what is [H+]?", "h_from_ph"),
        ("If [H+] = 1e-3 M, then what is the pH?", "ph_from_h"),
        ("What is the pH if [H+] = 1e-3 M? Show the steps, then box the answer.", "ph_from_h"),
        ("[H+] = 1e-3 M. Find the pH, then the pOH.", "ph_from_h"),
        ("What is [H+] at pH 3? Give the final answer to 2 s.f.", "h_from_ph"),
        ("What is [H+] at pH 4.5 to 2 SF?", "h_from_ph"),
        ("What is [H+] at pH 4 and 25 C?", "h_from_ph"),
    ],
)
def test_one_value_converted_is_answered(question: str, operation: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None and intent.chemistry_op == operation


# Review of #3106: an asked amount of something with no formula in the equation, or "after
# balancing" the equation, is no balance and no sole product.


@pytest.mark.parametrize(
    "question",
    [
        "How many moles of oxygen atoms are needed to react with 0.600 mol H2? 2H2 + O2 -> 2H2O",
        "How many moles of the oxidizer are needed to react with 0.600 mol H2? 2H2 + O2 -> 2H2O",
        "How many moles are needed to react with 0.600 mol H2? 2H2 + O2 -> 2H2O",
    ],
)
def test_an_ask_naming_no_species_is_not_the_sole_product(question: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is None or intent.target != "H2O"


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        (
            "After balancing the equation H2 + O2 -> H2O, how many moles of O2 react with "
            "0.600 mol H2?",
            "n(O2) = 0.300 mol",
        ),
        (
            "By balancing N2 + H2 -> NH3, find how many moles of NH3 form from 3.0 mol H2",
            "n(NH3) = 2.0 mol NH3",
        ),
        ("How many grams of the product form from 0.600 mol H2? 2H2 + O2 -> 2H2O", None),
    ],
)
def test_balancing_said_on_the_way_answers_the_amount(question: str, answer: str | None) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None and intent.chemistry_op != "balance"
    if answer is not None:
        assert solve_chemistry(intent).answer == answer


@pytest.mark.parametrize(
    "question",
    [
        "What is [H+] if pH = 3.2? Give the final answer to two significant figures.",
        "If the pH is 3, then what is [H+]?",
        "What is the pH if [H+] = 1e-3 M? Round the final answer to 2 decimal places.",
    ],
)
def test_the_review_s_single_value_conversions_are_answered(question: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None and intent.chemistry_op in {"h_from_ph", "ph_from_h"}


# Chemistry round, 2026-12-18: each was a checked answer to another quantity.
@pytest.mark.parametrize(
    "question",
    [
        "How many hydrogen atoms are in 9.0 g of water?",
        # A solubility asked by mass, answered as the molar solubility.
        "BaSO4 has Ksp = 1.1e-10 at 25 C. What is its solubility in g/L?",
        "The Ksp of AgCl is 1.8e-10. Find its solubility in mg per litre.",
        # An unclosed bracket is no formula.
        "molar mass of K4[Fe(CN)6",
        # Review: a complex ion's charge is no subscript ([Fe(CN)6]4 was 847.81 g/mol).
        "What is the molar mass of [Fe(CN)6]4-?",
        "molar mass of [Cu(NH3)4]2+",
        "molar mass of the [Fe(H2O)6]3+ ion",
        # Review: an element inside, asked with "does … contain" or with its charge.
        "How many grams of sodium does 2.5 mol of Na2SO4 contain?",
        "How many grams of Na+ are in 2.5 mol of Na2SO4?",
        # Review: k per minute, its unit anywhere in its clause, with t in seconds.
        "A second-order reaction: [A]0 = 0.30 M, k = 1.2 in M^-1 min^-1, t = 20 s. What is [A]?",
        "A second-order reaction: [A]0 = 0.30 M, k = 1.2 with units of M^-1 min^-1, t = 20 s. "
        "What is [A]?",
        "A zero-order reaction: [A]0 = 0.30 M, k = 0.001 in M/min, t = 20 s. What is [A]?",
        # Review: a half-life asked in another unit than k's, however it is asked.
        "A second-order reaction has k = 0.54 M^-1 min^-1 and [A]0 = 0.20 M. What is its "
        "half-life? Give your answer in seconds.",
        "A second-order reaction has k = 0.54 M^-1 min^-1 and [A]0 = 0.20 M. How many seconds "
        "is the half-life?",
        "A first-order reaction has k = 0.0123 s^-1. What is its half-life in minutes?",
        # Review of #3138: each read a checked wrong value on the round-1 head.
        "What is the molar mass of [Fe(CN)6]4^-?",
        "What is the molar mass of [Fe(CN)6]4\u2013?",
        "What is the molar mass of [Cu(NH3)4]2 +?",
        "A zero-order reaction has k = 0.010 M/min and [A]0 = 0.80 M. Find the half-life "
        "(seconds).",
        "A zero-order reaction has k = 0.010 M/min and [A]0 = 0.80 M. Find the half-life in secs.",
        "A zero-order reaction has k = 0.010 M/min and [A]0 = 0.80 M. Find the half-life in hrs.",
        "A zero-order reaction has k = 0.010 M/min and [A]0 = 0.80 M. Find the half-life in "
        "milliseconds.",
        "How many grams of sodium are found in 2.5 mol of Na2SO4?",
        "How many grams of sodium does 2.5 mol of Na2SO4 have?",
        "How many grams of sodium are in 250 mL of a 0.10 M Na2SO4 solution?",
        # Review of #3138, round 2: k's unit stated in the next sentence, and "mins".
        "A second-order reaction: [A]0 = 0.30 M, k = 0.50. The unit of k is M^-1 min^-1. "
        "If t = 20 s, what is [A]?",
        "A zero-order reaction: [A]0 = 0.30 M, k = 0.001 M/mins, t = 20 s. What is [A]?",
        # A k with no unit of its own beside a time ("over 2 h"): no unit for its half-life.
        "A second-order reaction has k = 0.040 over 2 h and [A]0 = 0.30 M. What is its half-life?",
    ],
)
def test_a_reading_of_another_quantity_is_declined(question: str) -> None:
    assert extract_chemistry_intent(question) is None


@pytest.mark.parametrize(
    ("question", "shown"),
    [
        # A formula with a bracketed complex is read whole, never its first symbols (156.39).
        ("Molar mass of K4[Fe(CN)6]?", "368.35 g/mol"),
        ("molar mass of [Cu(NH3)4]SO4", "227.73 g/mol"),
        # The compound itself, or an element its reader names, still reads.
        ("How many grams are in 2.5 mol of Na2SO4?", "3.6 × 10^2 g"),
        ("How many grams of oxygen are in 10 g of H2O?", "8.9 g"),
        ("The Ksp of AgCl is 1.8e-10. Find its molar solubility.", "1.3 × 10^-5"),
        # A charge written apart from the complex, or none after it, still reads.
        ("molar mass of [Fe(CN)6]^4-", "211.95 g/mol"),
        ("molar mass of [Ag(NH3)2]+", "141.93 g/mol"),
        ("molar mass of [Co(NH3)6]Cl3", "267.47 g/mol"),
        ("molar mass of Na[Al(OH)4]", "118.00 g/mol"),
        # A half-life is in k's own time unit; one asked in that unit stays.
        (
            "A second-order reaction has k = 0.54 M^-1 s^-1 and [A]0 = 0.20 M. What is its "
            "half-life?",
            "t₁/₂ = 9.3 s",
        ),
        (
            "A zero-order reaction has [A]0 = 0.80 M and k = 0.010 M/min. Find its half-life.",
            "t₁/₂ = 40 min",
        ),
        (
            "A second-order reaction has k = 1.2 1/(M·h) and [A]0 = 0.5 M. Find the half-life.",
            "t₁/₂ = 1.7 h",
        ),
        (
            "A first-order reaction has k = 0.25 min^-1. What is its half-life in minutes?",
            "2.8 min",
        ),
        # Review of #3138: a bracketed salt's hydrate, a bare-period hydrate, "in H2O".
        ("What is the molar mass of K4[Fe(CN)6].3H2O?", "422.39 g/mol"),
        ("What is the molar mass of K4[Fe(CN)6]*3H2O?", "422.39 g/mol"),
        ("What is the molar mass of [Cu(NH3)4]SO4.H2O?", "245.74 g/mol"),
        ("What is the molar mass of CuSO4.H2O?", "177.62 g/mol"),
        (
            "The first-order hydrolysis of sucrose in H2O has k = 6.2e-5 s^-1. What is its "
            "half-life?",
            "1.1 × 10^4 s",
        ),
        (
            "A second-order reaction has k = 0.54 M^-1 s^-1 and [A]0 = 0.20 M in H2O. What is "
            "the half-life?",
            "t₁/₂ = 9.3 s",
        ),
        (
            "A zero-order reaction has k = 0.010 M/min and [A]0 = 0.80 M. Find the half-life "
            "in mins.",
            "t₁/₂ = 40 min",
        ),
        # A fact about atoms said beside the question is no question about them.
        (
            "Water has two hydrogen atoms in each molecule. How many molecules are in 9.0 g "
            "of water?",
            "3.0 × 10^23 particles",
        ),
        ("How many grams are in 2.0 mol of CO2? (CO2 has two O atoms in every molecule.)", "88 g"),
        ("How many grams of Na2SO4 are in 250 mL of a 0.10 M Na2SO4 solution?", "3.6 g"),
        # One element inside the compound: its own mass (2.5 x 2 x 22.99 g), never the
        # compound's 360 g, which the binder once gave and #3138 declined.
        ("How many grams of sodium are in 2.5 mol of Na2SO4?", "1.1 × 10^2 g"),
        # "Ms^-1" is molar seconds, never milliseconds (review of #3138, round 2: "40 ms").
        (
            "A zero-order reaction has k = 0.010 Ms^-1 and [A]0 = 0.80 M. Find its half-life.",
            "t₁/₂ = 40 (in the time unit of k)",
        ),
        (
            "A second-order reaction has k = 0.54 1/Ms and [A]0 = 0.20 M. What is the half-life?",
            "t₁/₂ = 9.3 (in the time unit of k)",
        ),
    ],
)
def test_the_asked_quantity_still_reads(question: str, shown: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None
    assert solve_chemistry(intent).answer_value == shown
