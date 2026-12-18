# ruff: noqa: RUF002, RUF003 -- the working writes a minus and a multiplication sign.
"""What is left of a named reactant when every reactant's amount is stated (``excess_left``).

Every value worked by hand with the element table's masses (N2 28.014, H2 2.016, O2 31.998
g/mol). Live (2026-12-07): "you start with 42.0 g of N₂ and 9.0 g of H₂ … How much H₂ is left
over?" had no reading. H₂ is the limiting reagent: 4.464 mol / 3 = 1.488 reaction units
against N₂'s 1.499, so none of it is left, and (1.4993 − 1.4881) mol × 28.014 g/mol = 0.31 g of
N₂ is. The live card also stated "and produce 20.0 g of NH₃": a product's amount may say the
reaction stopped short, so that wording declines (review of #2953).
"""

from __future__ import annotations

import pytest

from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.request import is_chemistry_question
from app.modules.chemistry.solvers import solve_chemistry
from app.services.solving import SolveServiceError

_AMMONIA = "For N₂ + 3H₂ → 2NH₃, you start with 42.0 g of N₂ and 9.0 g of H₂."
_WATER = "2H2 + O2 -> 2H2O. 4.0 g of H2 and 40.0 g of O2 react."


def _answer(question: str) -> tuple[str, str]:
    intent = extract_chemistry_intent(question)
    assert intent is not None, question
    return intent.chemistry_op, solve_chemistry(intent).answer


def _operation(question: str) -> str | None:
    """The operation that answers ``question``, or None when none does."""
    intent = extract_chemistry_intent(question)
    if intent is None:
        return None
    try:
        solve_chemistry(intent)
    except SolveServiceError:
        return None
    return intent.chemistry_op


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        # The live card's question, without its product's amount.
        (f"{_AMMONIA} How much H₂ is left over?", "Limiting reagent = H2; m(H2 left) = 0 g"),
        # The limiting reagent asked in moles: none left either.
        (f"{_AMMONIA} How many moles of H₂ remain?", "Limiting reagent = H2; n(H2 left) = 0 mol"),
        # The excess reactant: 0.011155 mol × 28.014 g/mol = 0.3125 g, a difference of two
        # nearly equal amounts, so to the givens' one decimal place (42.0 g, 9.0 g): 0.3 g.
        (f"{_AMMONIA} What mass of N₂ remains?", "Limiting reagent = H2; m(N2 left) = 0.3 g"),
        (f"{_AMMONIA} How much N₂ is left over?", "Limiting reagent = H2; m(N2 left) = 0.3 g"),
        # Asked in another unit: the data's usual figures, 0.011155 mol.
        (
            f"{_AMMONIA} How many moles of N₂ are left?",
            "Limiting reagent = H2; n(N2 left) = 0.011 mol",
        ),
        # Review of #2953, round 2: common wordings, and whole-number givens in another unit.
        (
            f"{_WATER} Calculate how much O2 is left over.",
            "Limiting reagent = H2; m(O2 left) = 8.3 g",
        ),
        (
            f"{_WATER} What’s the limiting reagent, and how much O2 remains?",
            "Limiting reagent = H2; m(O2 left) = 8.3 g",
        ),
        (
            "2H2 + O2 -> 2H2O. 2 mol H2 and 3 mol O2 react. How many grams of O2 are left over?",
            "Limiting reagent = H2; m(O2 left) = 64 g",
        ),
        # Review of #2953: a bare "left" is the same word list routing reads.
        (
            "N2 + 3H2 -> 2NH3. 42.0 g N2 and 9.0 g H2 react. How much N2 is left?",
            "Limiting reagent = H2; m(N2 left) = 0.3 g",
        ),
        (f"{_WATER} How much of the O2 is left?", "Limiting reagent = H2; m(O2 left) = 8.3 g"),
        # A unit asked after the substance: 0.25801 mol, to the 8.3 g's two figures.
        (
            f"{_WATER} How much O2 is left over, in moles?",
            "Limiting reagent = H2; n(O2 left) = 0.26 mol",
        ),
        # 32.00 − 31.998 g: nothing the givens' two places can tell from zero.
        (
            "2H2 + O2 -> 2H2O. 4.032 g of H2 and 32.00 g of O2 react. How much O2 is left over?",
            "Limiting reagent = H2; m(O2 left) = 0.00 g",
        ),
        # (1.2501 − 0.99206) mol × 31.998 g/mol = 8.256 g, to the two figures of 4.0 g.
        (
            f"{_WATER} Find the mass of excess O2 remaining.",
            "Limiting reagent = H2; m(O2 left) = 8.3 g",
        ),
        (f"{_WATER} How much of the O2 is left over?", "Limiting reagent = H2; m(O2 left) = 8.3 g"),
        (
            f"{_WATER} How many grams of O2 are in excess?",
            "Limiting reagent = H2; m(O2 left) = 8.3 g",
        ),
        # Amounts in moles: 3.0 − 2.0 / 2 = 2.0 mol of O2, 63.996 g.
        (
            "2H2 + O2 -> 2H2O. 2.0 mol H2 and 3.0 mol O2 react. How many moles of O2 are left over?",
            "Limiting reagent = H2; n(O2 left) = 2.0 mol",
        ),
        (
            "2H2 + O2 -> 2H2O. 2.0 mol H2 and 3.0 mol O2 react. How many grams of O2 remain?",
            "Limiting reagent = H2; m(O2 left) = 64 g",
        ),
        # A tie: both run out together, so neither is left.
        (
            "H2 + Cl2 -> 2HCl. 1.0 mol H2 and 1.0 mol Cl2 react. How many moles of Cl2 remain?",
            "Limiting reagent = H2 and Cl2; n(Cl2 left) = 0 mol",
        ),
    ],
)
def test_the_reactant_left_is_its_amount_less_what_the_limiting_one_lets_react(
    question: str, answer: str
) -> None:
    assert _answer(question) == ("excess_left", answer)


def test_the_limiting_reagent_asked_is_used_up() -> None:
    intent = extract_chemistry_intent(f"{_AMMONIA} How much H₂ is left over?")
    assert intent is not None
    result = solve_chemistry(intent)
    assert result.find == "Mass of H2 left over"
    assert result.substitution[-1] == (
        "H2 is the limiting reagent: it is used up, so m(H2 left) = 0 g"
    )


def test_the_excess_reactant_works_out_what_reacts_and_what_is_left() -> None:
    intent = extract_chemistry_intent(f"{_AMMONIA} What mass of N₂ remains?")
    assert intent is not None
    assert intent.species == {"N2": 42.0, "H2": 9.0}
    assert intent.units == {"known": "g", "find": "g"}
    result = solve_chemistry(intent)
    assert result.answer_value == "0.3 g"
    assert result.substitution[-2:] == (
        "n(N2) used = 1.488 mol × 1 = 1.488 mol",
        "excess N2 = (1.499 mol − 1.488 mol) × 28.014 g/mol = 0.3 g",
    )


@pytest.mark.parametrize(
    ("question", "operation"),
    [
        # A percent yield: the product's mass is the actual yield, and nothing asks a leftover.
        (
            "For N₂ + 3H₂ → 2NH₃, you start with 42.0 g of N₂ and 9.0 g of H₂ and produce "
            "20.0 g of NH₃. What is the percent yield?",
            None,
        ),
        # The theoretical yield is the limiting reagent's product.
        (f"{_AMMONIA} How many grams of NH₃ form?", "limiting_mass"),
        # Only one reactant's mass: how much of the other there was is not stated.
        (
            "For N₂ + 3H₂ → 2NH₃, 42.0 g of N₂ reacts with excess H₂. How much H₂ is left over?",
            None,
        ),
        ("2H2 + O2 -> 2H2O. 4.0 g of H2 reacts with excess O2. How many grams of O2 remain?", None),
        # Which reactant is in excess asks no amount.
        (f"{_AMMONIA} Which reactant is in excess?", None),
        # Review of #2953, round 2. How far the reaction went is stated: no completion.
        (
            "N2 + 3H2 -> 2NH3. 42.0 g of N2 and 9.0 g of H2 react until 10.0 g of NH3 forms. "
            "How much N2 is left over?",
            None,
        ),
        (
            f"{_WATER} The reaction stops when 1.0 mol of H2O has formed. How much O2 is left over?",
            None,
        ),
        # What the remaining O2 would do next is no leftover, nor a product's yield.
        (f"{_WATER} How many grams of the remaining O2 would react with 1.0 g more H2?", None),
        # A product asked beside the leftover.
        (
            "N2 + 3H2 -> 2NH3. 42.0 g of N2 and 9.0 g of H2 react. State the limiting reagent, "
            "the mass of NH3 produced, and how much N2 remains.",
            None,
        ),
        (
            "N2 + 3H2 -> 2NH3. 42.0 g of N2 and 9.0 g of H2 react. Find the mass of N2 left over "
            "and the mass of NH3 formed.",
            None,
        ),
        # Whole-number givens cannot tell 0.21 g of N2 from none: declined, never "0 g".
        ("N2 + 3H2 -> 2NH3. 28 g of N2 and 6 g of H2 react. How much N2 is left over?", None),
        # 6.25 × 10^-5 mol of O2 is inside the givens' own ±0.005 g: declined.
        (
            "2H2 + O2 -> 2H2O. 4.032 g of H2 and 32.00 g of O2 react. How many moles of O2 are "
            "left over?",
            None,
        ),
        # A product and a leftover asked at once: the yield's reader keeps it, as before.
        (f"{_AMMONIA} How many grams of NH₃ form? How much N₂ is left over?", "limiting_mass"),
        # A leftover in litres is no unit this reader answers in.
        (f"{_WATER} How many liters of O2 are left over?", None),
        # Review of #2953. A reactant named only in a condition, a product asked.
        (
            "2H2 + O2 -> 2H2O. 4.0 g of H2 and 40.0 g of O2 react. If O2 is in excess, what "
            "mass of water forms?",
            "limiting_mass",
        ),
        (f"{_WATER} How many grams of product form, assuming excess O2?", "limiting_mass"),
        # Units no leftover is answered in.
        (f"{_WATER} How many mL of O2 are left over?", None),
        (f"{_WATER} How many kg of O2 remain?", None),
        # A product asked in the same sentence: the leftover alone is not the answer.
        # "water" is read as H2O (QA, 2026-12-17): the same reading as the formula's.
        (f"{_WATER} How much water forms and how much O2 remains?", "limiting_mass"),
        (f"{_WATER} How much H2O forms and how much O2 remains?", "limiting_mass"),
        # A reactant stated twice: which amount is taken is not read.
        (
            "2H2 + O2 -> 2H2O. 4.0 g of H2 and 40.0 g of O2 react, and 1.0 g of H2 remains. "
            "How much O2 is left over?",
            None,
        ),
        # One reactant: no limiting reagent to compare.
        (
            "CaCO3 -> CaO + CO2. 50 g of CaCO3 is heated. How much CaCO3 remains if 11 g of "
            "CO2 is released?",
            None,
        ),
    ],
)
def test_look_alikes_are_not_read_as_a_leftover(question: str, operation: str | None) -> None:
    assert _operation(question) == operation


@pytest.mark.parametrize(
    ("question", "chemistry"),
    [
        ("N2 + 3H2 -> 2NH3. 42.0 g N2 and 9.0 g H2 react. How much N2 is left?", True),
        (f"{_WATER} How much of the O2 is left over?", True),
        # A leftover word beside an arrow that is no weighed reactant's (review of #2953).
        (
            "Graph with edges A -> B, B -> C, C -> D. After removing B, how many edges remain?",
            False,
        ),
        ("Uranium decays U -> Th + He. How much of 10 g of U remains after two half-lives?", False),
    ],
)
def test_a_leftover_word_asks_chemistry_only_of_a_weighed_reactant(
    question: str, chemistry: bool
) -> None:
    assert is_chemistry_question(question) is chemistry


def test_the_yields_excess_line_is_the_leftovers_one_value() -> None:
    # Review of #2953, round 2: one leftover, one value, whichever answer prints it.
    question = (
        "N2 + 3H2 -> 2NH3. 42.0 g of N2 and 9.0 g of H2 react. How many grams of NH3 form? "
        "How much N2 is left over?"
    )
    intent = extract_chemistry_intent(question)
    assert intent is not None and intent.chemistry_op == "limiting_mass"
    assert solve_chemistry(intent).substitution[-1] == (
        "excess N2 = (1.499 mol − 1.488 mol) × 28.014 g/mol = 0.3 g"
    )
    # A leftover whole-number givens cannot tell from zero gets no line, never "= 0 g".
    whole = extract_chemistry_intent(
        "N2 + 3H2 -> 2NH3. 28 g of N2 and 6 g of H2 react. How many grams of NH3 form?"
    )
    assert whole is not None
    assert not any(line.startswith("excess") for line in solve_chemistry(whole).substitution)


# Review of #2953, round 3 (local review of c2ad586b9): the reader allows only setup words, so
# any word saying the reaction went otherwise, or asking more, declines it.
_W = "2H2 + O2 -> 2H2O. 4.0 g of H2 and 40.0 g of O2"
_CH4 = "CH4 + 2O2 -> CO2 + 2H2O. 16.0 g of CH4 and 48.0 g of O2"


@pytest.mark.parametrize(
    "question",
    [
        f"{_W} react, but only a quarter of the H2 is consumed. How much O2 is left over?",
        f"{_W} are ignited, but half the H2 burns. How much O2 is left over?",
        f"{_W} react. Two thirds of the H2 is used up. How much O2 is left over?",
        f"{_CH4} react. If half the O2 reacts, how much CH4 is left?",
        f"{_W} react. Then 2.0 g more H2 is added. How much O2 is left over?",
        f"{_W} react. If the H2 were doubled, how much O2 would be left over?",
        f"{_W} react. Double the H2. How much O2 is left over?",
        f"{_W} react. If we used twice as much H2, how much O2 would remain?",
        "N2 + 3H2 ⇌ 2NH3. 28.0 g of N2 and 10.0 g of H2 are sealed in a flask and reach "
        "equilibrium. How much N2 remains?",
        "N2 + 3H2 <=> 2NH3. 28.0 g of N2 and 10.0 g of H2 react. How much H2 remains?",
        "N2 + 3H2 <-> 2NH3. 28.0 g of N2 and 10.0 g of H2 react. How much H2 remains?",
        "N2 + 3H2 ⇄ 2NH3. 28.0 g of N2 and 10.0 g of H2 react. How much H2 remains?",
        "2SO2 + O2 ⇌ 2SO3. 64.0 g of SO2 and 32.0 g of O2 react in a closed container. How "
        "much O2 remains?",
        f"{_CH4} are mixed. The reaction produces 10.0 g of CO2 before stopping. How much CH4 "
        "is left?",
        f"{_W} are mixed but the reaction never starts. How much O2 is left over?",
        f"{_W} are mixed. The spark fails. How much O2 is left over?",
        f"{_W} react. Some of the H2 escapes before it burns. How much O2 is left over?",
        f"{_W} are ignited, but the H2 only partly burns. How much O2 is left over?",
        f"{_W} react for 5 minutes. How much O2 is left over?",
        f"{_CH4} are mixed but only 10.0 g of CO2 is produced. How much CH4 is left?",
        f"{_CH4} are mixed and 10.0 g of CO2 is produced. How much CH4 is left?",
        f"{_W} react. How much O2 is left over? If 2.0 g more H2 were added, how much O2 would "
        "be left over?",
        f"{_W} react. How much O2 is left over? Assume 90% of H2 reacts.",
        f"{_W} react. How much O2 is left over? How much H2 is left over?",
    ],
)
def test_a_question_with_anything_but_setup_declines(question: str) -> None:
    assert _operation(question) != "excess_left", question


@pytest.mark.parametrize(
    "question",
    [
        f"{_W} react. How many grams of H2O form? What is the mass of the remaining O2?",
        f"{_W} react. How many grams of H2O form, and what mass of unreacted O2 is there?",
        f"{_W} react. Find the limiting reagent, the mass of H2O produced and the mass of "
        "unreacted O2.",
    ],
)
def test_a_product_asked_beside_the_remaining_reactant_stays_the_yields(question: str) -> None:
    assert _answer(question) == ("limiting_mass", "Limiting reagent = H2; 36 g H2O")


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        # The asked reactant's own given sets the places, and a leftover that is no
        # near-cancelling difference keeps the data's figures: 5.00 g less 2.537 g.
        (
            "2Al + 3Cl2 -> 2AlCl3. 5.00 g of Al and 10.0 g of Cl2 react. How much Al is left over?",
            "Limiting reagent = Cl2; m(Al left) = 2.46 g",
        ),
        (
            f"{_CH4} react. How much CH4 is left over?",
            "Limiting reagent = O2; m(CH4 left) = 3.97 g",
        ),
        (
            "Fe2O3 + 3CO -> 2Fe + 3CO2. 1.60 g of Fe2O3 and 1.00 g of CO react. How much CO is "
            "left over?",
            "Limiting reagent = Fe2O3; m(CO left) = 0.158 g",
        ),
        (
            "2H2 + O2 -> 2H2O. 2.0 mol of H2 and 3.0 mol of O2 react. What is the limiting "
            "reagent and how much O2 is in excess?",
            "Limiting reagent = H2; n(O2 left) = 2.0 mol",
        ),
    ],
)
def test_a_clean_question_is_answered(question: str, answer: str) -> None:
    assert _answer(question) == ("excess_left", answer)


def test_the_yields_excess_line_keeps_the_datas_figures() -> None:
    intent = extract_chemistry_intent(
        "N2 + 3H2 -> 2NH3. 28.0 g of N2 and 10.0 g of H2 react. How many grams of NH3 form?"
    )
    assert intent is not None
    assert solve_chemistry(intent).substitution[-1] == (
        "excess H2 = (4.9603 mol − 2.9985 mol) × 2.016 g/mol = 3.96 g"
    )


@pytest.mark.parametrize(
    "question",
    [
        # Any product's amount: below the theoretical 36 g of H2O, the reaction stopped short.
        f"{_W} react to form 9.0 g of H2O. How much O2 is left over?",
        f"{_W} react and produce 9.0 g of H2O. How much O2 is left over?",
        f"{_W} react and produce 18.0 g of H2O. How much O2 is left over?",
        # The live card: its 20.0 g of NH3 is not the 51 g the reaction could make.
        "For N₂ + 3H₂ → 2NH₃, you start with 42.0 g of N₂ and 9.0 g of H₂ and produce 20.0 g of "
        "NH₃. How much H₂ is left over?",
    ],
)
def test_a_stated_product_amount_declines(question: str) -> None:
    assert _operation(question) is None, question


def test_a_product_named_without_an_amount_is_setup() -> None:
    question = (
        "42.0 g of N2 reacts with 9.0 g of H2 to form NH3: N2 + 3H2 -> 2NH3. How much N2 is "
        "left over?"
    )
    assert _answer(question) == ("excess_left", "Limiting reagent = H2; m(N2 left) = 0.3 g")


@pytest.mark.parametrize(
    ("asked", "answer"),
    [
        # 0.8 x 1.48810 mol of N2 reacts = 33.350 g; 42.0 - 33.350 = 8.65 g (corpus xl-20), to the
        # data's one decimal place.
        ("N2", "Limiting reagent = H2; m(N2 left) = 8.7 g"),
        # At a yield the limiting reagent is not used up: (4.4643 - 3.5714) mol x 2.016.
        ("H2", "Limiting reagent = H2; m(H2 left) = 1.8 g"),
    ],
)
def test_a_stated_yield_leaves_what_did_not_react(asked: str, answer: str) -> None:
    """Declined, the model answered "how much N2 is left at an 80% yield" alone, and called N2
    the limiting reagent: 8.4 g for 8.65 g (live STEM check, 2026-12-18)."""
    question = (
        "N2 + 3H2 -> 2NH3. 42.0 g of N2 and 9.0 g of H2 react with a 80% yield. "
        f"How much {asked} is left over?"
    )
    assert _answer(question) == ("excess_left", answer)
