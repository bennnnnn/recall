"""Conversions bind the substance and the quantities independently of clause order."""

from itertools import permutations

import pytest

from app.modules.chemistry.binding import bind_chemistry_intent
from app.modules.chemistry.elements import BY_SYMBOL
from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.solvers import solve_chemistry
from app.services.subjects.dispatch import detect_subject


@pytest.mark.parametrize("symbol", sorted(BY_SYMBOL))
def test_element_symbol_in_both_directions(symbol: str) -> None:
    for prompt, op in (
        (f"How many moles are in 48.0 g of {symbol}?", "mass_to_moles"),
        (f"Convert 0.50 mol of {symbol} to grams.", "moles_to_mass"),
        (f"Given m = 36 g of pure {symbol}, calculate the moles.", "mass_to_moles"),
        (f"Given n = 2 mol of pure {symbol}, calculate the mass.", "moles_to_mass"),
    ):
        assert detect_subject(prompt) == "chemistry"
        intent = extract_chemistry_intent(prompt)
        assert intent is not None
        assert (intent.formula, intent.chemistry_op) == (symbol, op)
        assert solve_chemistry(intent).answer_value


@pytest.mark.parametrize(
    ("substance", "formula", "mass", "molar"),
    [
        ("Mg", "Mg", "48.0 g", "24.0"),
        ("magnesium", "Mg", "0.0480 kg", "24.0"),
        ("water", "H2O", "36000 mg", "18.0"),
        ("H₂O", "H2O", "36.0 grams", "18.0"),
        ("sodium chloride", "NaCl", "117 g", "58.5"),
        ("CuSO4·5H2O", "CuSO4·5H2O", "500. g", "250"),
    ],
)
@pytest.mark.parametrize(
    "template",
    [
        "How many moles are in {mass} of {substance}? Use a molar mass of {molar} g/mol.",
        "Given M = {molar} g/mol, convert {mass} of {substance} to moles.",
        "{mass} {substance} (M = {molar} g/mol). Find the amount in moles.",
        "The molar mass of {substance} is {molar} g/mol. How many moles are in {mass}?",
    ],
)
def test_supplied_mass_is_a_given(
    substance: str, formula: str, mass: str, molar: str, template: str
) -> None:
    prompt = template.format(substance=substance, mass=mass, molar=molar)
    assert detect_subject(prompt) == "chemistry"
    extracted = extract_chemistry_intent(prompt)
    assert extracted is not None
    for intent in (bind_chemistry_intent(prompt), extracted):
        assert intent is not None
        assert (intent.formula, intent.chemistry_op) == (formula, "mass_to_moles")
        assert intent.params == pytest.approx(
            {"mass": 2 * float(molar), "molar_mass": float(molar)}
        )
    answer = solve_chemistry(extracted)
    assert answer.answer_value == "2.00 mol"
    assert f"M({formula}) = {molar} g/mol" in answer.given
    assert any(f"{molar} g/mol" in row for row in answer.substitution)


@pytest.mark.parametrize(
    ("prompt", "answer"),
    [
        ("How many mmol in 0.0480 g Mg? Use 24.0 grams per mole.", "2.00 mmol"),
        ("Convert 2.00 mol of Mg to kg. M = 24.0 g/mol.", "0.0480 kg"),
        ("How many moles in 3.60 × 10^4 mg of water? M = 18.0 g/mol.", "2.00 mol"),
        ("Find the mass of 2.00 mol of Mg (M = 24.0 g/mol)", "48.0 g"),
        ("Using 0.0240 kg/mol, convert 2.00 mol of magnesium to grams.", "48.0 g"),
        ("How many mg is 2.00 mmol of Mg? M(Mg) = 24.0 g/mol.", "48.0 mg"),
        ("How many moles in 48.0 g Mg? M = 24.0 g mol⁻¹", "2.00 mol"),
        ("How much does 0.500 mol of water weigh?", "9.01 g"),
        ("What is the mass of 0.500 mol of oxygen gas?", "16.0 g"),
        ("Convert 0.0480 kg of magnesium to moles.", "1.97 mol"),
        ("How many moles are in 48.0 g of Mg?", "1.97 mol"),
        ("How many moles are in 36 g of water? Show the steps.", "2.0 mol"),
        ("What is the mass of 2 mol of carbon dioxide?", "88 g"),
    ],
)
def test_units_and_table_fallback(prompt: str, answer: str) -> None:
    assert detect_subject(prompt) == "chemistry"
    intent = extract_chemistry_intent(prompt)
    assert intent is not None
    assert solve_chemistry(intent).answer_value == answer


@pytest.mark.parametrize(
    "prompt",
    [
        "Given the molar mass of Mg is 24 g/mol, how many moles are present?",
        "How many moles in 48 g of Mg? M = 24 g/mol. M = 25 g/mol.",
        "How many moles in 48 g of Mg? Use the molar mass of NaCl, 58 g/mol.",
        "How many moles in 48 g of Mg? M = 0 g/mol.",
        "How many moles in 48 g of Mg? M = -24 g/mol.",
        "How many moles in 48 g of Mg? M = 1e500 g/mol.",
        "How many moles in 1e-500 g of Mg?",
        "How many moles in 48 g of Mg? M = 24 g/L.",
        "How many moles in 48 g of Mg? M = 24.",
        "How many moles in 48 g of Mg? M = 24 g/mol or 25 g/mol.",
        "How many moles in 48 g of Mg? Do not use 24 g/mol.",
        "How many moles in 48 g of Mg? Use 24 g/mol for Na.",
        "How many moles in 48 g of NaCl and 12 g of Mg?",
        "How many moles in 48 g of Mg? Also calculate the yield.",
        "How many moles in 48 g of Mg? Use 24 g/mol. How much gas is produced?",
        "How many moles in 48 g of Xx?",
        "How many moles in 48 g of mg?",
        "Find the mass of 2.00 mol of H2O to the nearest mole.",
        "Convert 2.00 mol of H2O to kilograms to the nearest gram.",
        "How many moles in 48 g of carbon monoxide and water?",
        "Translate 'How many moles are in 48 g of Mg?'",
        "How many moles are in my garden?",
    ],
)
def test_partial_or_conflicting_readings_decline(prompt: str) -> None:
    assert extract_chemistry_intent(prompt) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prompt", "mass", "answer"),
    [
        ("How many moles are in 48.0 g of Mg?", "24.305", "1.97"),
        ("How many moles are in 48.0 g of Mg? Use 24.0 g/mol.", "24.0", "2.00"),
        ("M = 24.0 g/mol. Convert 48.0 g magnesium to moles.", "24.0", "2.00"),
    ],
)
async def test_saved_card_uses_the_same_molar_mass(
    prompt: str, mass: str, answer: str, thread_sympy_executor: None
) -> None:
    from app.tests.behavior.cases import Case, Expect
    from app.tests.behavior.harness import route_case, saved_reply

    route = await route_case(Case("mass-conversion", "chemistry", prompt, Expect(), ""))
    assert route.solved and route.instant_text
    reply = await saved_reply(route)
    assert reply.count(rf"{mass}\,\mathrm{{g/mol}}") == 2
    _, marker, card = reply.partition("```answer")
    assert marker and "verified: true" in card
    assert rf"{answer}\,\mathrm{{mol}}" in card.split("```")[0]


@pytest.mark.parametrize(
    ("quantity", "unit"),
    [("the amount of substance", "mol"), ("the number of moles", "mol"), ("the mass", "g")],
)
@pytest.mark.parametrize(
    "frame",
    [
        "Determine {quantity} in {given} of water.",
        "Given {label} of {given} of water, calculate {quantity}.",
        "What is {quantity} of water corresponding to {given}?",
        "I have {given} of water. What is {quantity}?",
        "Using 18.0 g/mol, work out {quantity} in {given} of water.",
    ],
)
def test_quantity_phrases_and_given_labels(quantity: str, unit: str, frame: str) -> None:
    given, label = ("36 g", "a mass") if unit == "mol" else ("2 mol", "an amount of substance")
    prompt = frame.format(quantity=quantity, given=given, label=label)
    assert detect_subject(prompt) == "chemistry"
    intent = extract_chemistry_intent(prompt)
    assert intent is not None
    assert solve_chemistry(intent).answer_value == ("2.0 mol" if unit == "mol" else "36 g")


@pytest.mark.parametrize(
    "prompt",
    [
        "Determine the amount of substance in 36 g of water and alcohol.",
        "Determine the amount of substance in 36 g of water using a molar mass of 18 g/L.",
        "Find the mass and amount of substance in 36 g of water.",
        "Determine the amount of substance in 36 g of water and explain the decay.",
    ],
)
def test_a_complete_quantity_name_is_not_permission_to_discard_text(prompt: str) -> None:
    assert extract_chemistry_intent(prompt) is None


@pytest.mark.parametrize("link", [": ", "=", " ≈ ", " is ", " equals "])
@pytest.mark.parametrize(
    ("label", "sample", "target", "answer"),
    [
        ("mass", "36 g", "amount of substance", "2.0 mol"),
        ("amount of substance", "2 mol", "mass", "36 g"),
    ],
)
def test_worksheet_labels(link: str, label: str, sample: str, target: str, answer: str) -> None:
    prompt = f"Given {label}{link}{sample} of water, calculate the {target}."
    assert detect_subject(prompt) == "chemistry"
    intent = extract_chemistry_intent(prompt)
    assert intent is not None
    assert solve_chemistry(intent).answer_value == answer


@pytest.mark.parametrize("sample", ["36 g", "0.036 kg", "2 mol", "2000 mmol"])
@pytest.mark.parametrize("quantity", ["molar mass", "molecular weight"])
def test_sample_does_not_supply_a_molar_mass(sample: str, quantity: str) -> None:
    prompt = f"I have {sample} of water. What is the {quantity} of water?"
    assert detect_subject(prompt) == "chemistry"
    intent = extract_chemistry_intent(prompt)
    assert intent is not None
    assert (intent.chemistry_op, intent.formula) == ("molar_mass", "H2O")
    assert solve_chemistry(intent).answer_value == "18.02 g/mol"


@pytest.mark.parametrize(
    "prompt",
    [
        "Given massis 36 g of water, calculate the amount of substance.",
        "The molar mass of Mg is 24 g/L. How many moles in 48 g of Mg?",
        "The molar mass of Mg = 24. How many moles in 48 g of Mg?",
    ],
)
def test_malformed_input_is_not_a_question_about_the_label(prompt: str) -> None:
    assert extract_chemistry_intent(prompt) is None


@pytest.mark.parametrize("link", ["=", ": ", " is ", " ≈ "])
@pytest.mark.parametrize(
    ("symbol", "given", "target", "expected"),
    [("m", "36 g", "moles", "2.0 mol"), ("n", "2 mol", "mass", "36 g")],
)
def test_conversion_input_symbols(
    symbol: str, given: str, link: str, target: str, expected: str
) -> None:
    prompt = f"Given {symbol}{link}{given} of water, calculate the {target}."
    assert detect_subject(prompt) == "chemistry"
    intent = extract_chemistry_intent(prompt)
    assert intent is not None
    assert solve_chemistry(intent).answer_value == expected


@pytest.mark.parametrize(
    ("prompt", "formula", "answer"),
    [
        ("How many moles are in 36 g of pure water?", "H2O", "2.0 mol"),
        ("What is the mass in grams of 2 moles of solid NaCl?", "NaCl", "1.2 × 10^2 g"),
        ("Find the mass of 2 mol of pure NaCl.", "NaCl", "1.2 × 10^2 g"),
        ("Calculate the number of moles found in a 36 g sample of pure water.", "H2O", "2.0 mol"),
        ("What mass of pure sodium chloride is equivalent to 2 mol?", "NaCl", "1.2 × 10^2 g"),
        ("If you have 36 g of H2O, how many moles do you have?", "H2O", "2.0 mol"),
        ("Given m = 48.0 g of pure Mg and M = 24.0 g/mol, find the moles.", "Mg", "2.00 mol"),
    ],
)
def test_single_substance_sample(prompt: str, formula: str, answer: str) -> None:
    assert detect_subject(prompt) == "chemistry"
    intent = extract_chemistry_intent(prompt)
    assert intent is not None and intent.formula == formula
    assert solve_chemistry(intent).answer_value == answer


@pytest.mark.parametrize(
    "prompt",
    [
        "Given n = 36 g of water, calculate the moles.",
        "Given m = 2 mol of water, calculate the mass.",
        "Given M = 36 g of water, calculate the moles.",
        "Given m = 36 g of impure water, calculate the moles.",
        "How many moles are in 36 g of 80% pure water?",
        "How many moles are in 36 g of pure water and alcohol?",
        "Find the mass of 2 mol of pure NaCl and calculate the pH.",
    ],
)
def test_mismatched_labels_and_mixtures_decline(prompt: str) -> None:
    assert extract_chemistry_intent(prompt) is None


@pytest.mark.parametrize("opener", ["What is", "What's", "What’s", "whats"])
@pytest.mark.parametrize(
    ("ask", "answer"),
    [("the mass of 2 mol of H2O", "36 g"), ("the amount of substance in 36 g of water", "2.0 mol")],
)
def test_question_openers(opener: str, ask: str, answer: str) -> None:
    prompt = f"{opener} {ask}"
    assert detect_subject(prompt) == "chemistry"
    intent = extract_chemistry_intent(prompt)
    assert intent is not None
    assert solve_chemistry(intent).answer_value == answer


@pytest.mark.parametrize(
    "note",
    [
        "water contains dissolved salt.",
        "water has impurities.",
        "water contains ethanol",
        "water has two oxygen atoms in each molecule.",
        "water has two chlorine atoms in every molecule.",
        "CO2 has two O atoms in every molecule.",
        "water has two H atoms in each molecule and dissolved salt.",
    ],
)
def test_sample_context_cannot_change_composition(note: str) -> None:
    prompt = f"How many moles are in a 36 g sample of water? ({note})"
    assert bind_chemistry_intent(prompt) is None
    assert extract_chemistry_intent(prompt) is None


@pytest.mark.parametrize(
    "note",
    [
        "water has two hydrogen atoms in each molecule.",
        "H2O contains one O atom per molecule.",
        "water has 2 H atoms in every molecule.",
    ],
)
def test_formula_confirms_the_annotation(note: str) -> None:
    prompt = f"How many moles are in a 36 g sample of water? ({note})"
    intent = extract_chemistry_intent(prompt)
    assert intent is not None
    assert solve_chemistry(intent).answer_value == "2.0 mol"


@pytest.mark.parametrize(
    "lead", ["Can you", "Could you", "Hi, would you please", "Help me", "I need to know"]
)
@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("calculate how many moles are in 36 g of H2O?", "2.0 mol"),
        ("find the mass of 2 mol of H2O?", "36 g"),
    ],
)
def test_request_lead_keeps_the_calculation(lead: str, question: str, expected: str) -> None:
    prompt = f"{lead} {question}"
    assert detect_subject(prompt) == "chemistry"
    intent = extract_chemistry_intent(prompt)
    assert intent is not None
    assert solve_chemistry(intent).answer_value == expected


@pytest.mark.parametrize(
    "prompt",
    [
        "Could you translate 'find the mass of 2 mol of H2O'?",
        "Can you calculate how many moles are in 36 g of H2O and explain its polarity?",
        "HI, find the mass of 2 mol of H2O.",
        "Could you find the mass of 2 mol of H2O and HI?",
    ],
)
def test_request_lead_preserves_other_tasks_and_substances(prompt: str) -> None:
    assert extract_chemistry_intent(prompt) is None


@pytest.mark.parametrize(
    ("prompt", "answer", "givens"),
    [
        (
            "How many moles are in 0.018 kg of water? M = 18.0 g/mol.",
            "1.0 mol",
            ("m = 0.018 kg = 18 g", "M(H2O) = 18.0 g/mol"),
        ),
        (
            "M = 0.0180 kg/mol. How many moles are in 18 g of water?",
            "1.0 mol",
            ("m = 18 g", "M(H2O) = 0.0180 kg/mol = 18.0 g/mol"),
        ),
        (
            "M = 18.0 g/mol. Convert 18.00 g of water to moles.",
            "1.00 mol",
            ("m = 18.00 g", "M(H2O) = 18.0 g/mol"),
        ),
        (
            "Convert 0.018 kg of water to moles. M = 0.0180 kg/mol.",
            "1.0 mol",
            ("m = 0.018 kg = 18 g", "M(H2O) = 0.0180 kg/mol = 18.0 g/mol"),
        ),
        (
            "Convert 18000 mmol of water to grams. M = 18.0 g/mol.",
            "324 g",
            ("n = 18000 mmol = 18.000 mol", "M(H2O) = 18.0 g/mol"),
        ),
    ],
)
def test_equal_normalized_values_keep_separate_literals(
    prompt: str, answer: str, givens: tuple[str, str]
) -> None:
    intent = extract_chemistry_intent(prompt)
    assert intent is not None
    result = solve_chemistry(intent)
    assert result.answer_value == answer
    assert result.given == givens
    for row in givens:
        assert row.rsplit(" = ", 1)[-1] in result.substitution[0]


@pytest.mark.parametrize("formula", ["Ca(OH)2", "(NH4)2SO4", "Al2(SO4)3", "K4[Fe(CN)6]"])
def test_molar_mass_label_wraps_a_complete_formula(formula: str) -> None:
    prompt = f"Find the mass of 2 mol of {formula}. M({formula}) = 74 g/mol."
    intent = extract_chemistry_intent(prompt)
    assert intent is not None and intent.formula == formula
    assert intent.params["molar_mass"] == 74


@pytest.mark.parametrize("label", ["M(Ca(OH)2", "M(NaOH)", "M(Ca(OH)2))", "M(Ca(OH)2 and NaCl)"])
def test_molar_mass_label_must_match_the_sample(label: str) -> None:
    prompt = f"Find the mass of 2 mol of Ca(OH)2. {label} = 74 g/mol."
    assert extract_chemistry_intent(prompt) is None


@pytest.mark.parametrize(
    ("setup", "ask", "answer"),
    [
        ("The mass of H2O is 36 g", "the number of moles", "2.0 mol"),
        ("The amount of H2O is 2 mol", "the mass", "36 g"),
        ("The amount of substance of water = 2 mol", "the mass", "36 g"),
        ("The mass of sodium chloride: 58.44 g", "the amount", "1.000 mol"),
        ("The number of moles of Ca(OH)2 is 2 mol", "the mass", "1.5 × 10^2 g"),
    ],
)
@pytest.mark.parametrize("order", ["{setup}. Find {ask}.", "Find {ask}. {setup}."])
def test_given_quantity_can_name_its_substance(
    setup: str, ask: str, answer: str, order: str
) -> None:
    question = order.format(setup=setup, ask=ask)
    intent = extract_chemistry_intent(question)
    assert intent is not None
    assert solve_chemistry(intent).answer_value == answer


@pytest.mark.parametrize("name", ["water and NaCl", "NaCl in solution", "water with added salt"])
def test_given_label_keeps_other_substances_and_conditions(name: str) -> None:
    assert extract_chemistry_intent(f"The mass of {name} is 36 g. Find the moles.") is None


@pytest.mark.asyncio
async def test_saved_answer_only_respects_requested_precision(thread_sympy_executor: None) -> None:
    from app.tests.behavior.cases import Case, Expect
    from app.tests.behavior.harness import route_case, saved_reply

    question = "Find the mass of 2.00 mol of H2O to 2 decimal places, just the answer."
    route = await route_case(Case("answer-only", "chemistry", question, Expect(), ""))
    assert route.solved and route.instant_text
    reply = await saved_reply(route)
    assert "**Given**" not in reply and "**Substitution**" not in reply
    assert "verified: true" in reply and r"36.03\,\mathrm{g}" in reply


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("ask", "answer"),
    [
        ("Find the mass of 2 mol of H2O", r"40\,\mathrm{g}"),
        ("Find the number of moles in 40 g of water", r"2.0\,\mathrm{mol}"),
    ],
)
@pytest.mark.parametrize(
    "rate",
    [
        "use a molar mass of 20 g/mol",
        "use 20 g/mol",
        "use M = 20 g/mol",
        "the molecular weight is 20 g/mol",
    ],
)
async def test_conjoined_rate_reaches_the_checked_reply(
    ask: str, answer: str, rate: str, thread_sympy_executor: None
) -> None:
    from app.tests.behavior.cases import Case, Expect
    from app.tests.behavior.harness import route_case, saved_reply

    question = f"{ask} and {rate}."
    intent = extract_chemistry_intent(question)
    assert intent is not None and intent.params["molar_mass"] == 20
    route = await route_case(Case("joined-rate", "chemistry", question, Expect(), ""))
    assert route.solved and route.instant_text
    reply = await saved_reply(route)
    card = reply.partition("```answer")[2].split("```")[0]
    assert "verified: true" in card and answer in card


@pytest.mark.parametrize(
    "clause",
    [
        "NaCl and use a molar mass of 20 g/mol",
        "calculate the pH and use a molar mass of 20 g/mol",
        "use the molar mass of NaCl, 58 g/mol",
        "do not use a molar mass of 20 g/mol",
        "use 18 g/mol and 20 g/mol",
    ],
)
def test_rate_conjunction_cannot_drop_another_condition(clause: str) -> None:
    assert extract_chemistry_intent(f"Find the mass of 2 mol of H2O and {clause}.") is None


@pytest.mark.parametrize(
    ("sample", "ask", "answer"),
    [
        ("the mass of water is 40.0 g", "find the number of moles", "2.00 mol"),
        ("m = 0.0400 kg of H2O", "find the amount in mol", "2.00 mol"),
        ("I have 40000 mg of pure water", "find the amount of substance", "2.00 mol"),
        ("the amount of water is 2.00 mol", "find the mass", "40.0 g"),
        ("n = 2.00 mol of H2O", "find the mass in grams", "40.0 g"),
        ("I have 2000 mmol of pure water", "find the mass", "40.0 g"),
    ],
)
@pytest.mark.parametrize(
    "rate",
    [
        "M = 20.0 g/mol",
        "use a molar mass of 20.0 g/mol",
        "water has a molecular weight of 0.0200 kg/mol",
        "M(H2O) = 2.00e4 mg/mol",
    ],
)
@pytest.mark.parametrize("order", list(permutations(range(3))))
def test_assignment_order_does_not_change_the_conversion(
    sample: str, ask: str, answer: str, rate: str, order: tuple[int, ...]
) -> None:
    clauses = (sample, rate, ask)
    for separator in (" and ", ". ", "; ", ", "):
        prompt = separator.join(clauses[i] for i in order) + "."
        intent = extract_chemistry_intent(prompt)
        assert intent is not None, prompt
        assert intent.formula == "H2O" and intent.params["molar_mass"] == 20
        assert solve_chemistry(intent).answer_value == answer, prompt


@pytest.mark.parametrize(
    "extra",
    [
        "ethanol",
        "the sample is wet",
        "find the pH",
        "find the molar mass",
        "the mass is 40 g",
        "M = 21 g/mol",
        "use 20 g/L",
        "find the mass",
        "",
    ],
)
def test_every_joined_clause_must_have_a_unique_role(extra: str) -> None:
    for clauses in (
        ["find the moles in 40 g of water", "M = 20 g/mol"],
        ["the mass of water is 40 g", "M = 20 g/mol", "find the moles"],
    ):
        for index in range(len(clauses) + 1):
            prompt = " and ".join([*clauses[:index], extra, *clauses[index:]]) + "."
            assert extract_chemistry_intent(prompt) is None, prompt


@pytest.mark.parametrize(
    ("sample", "formula", "state"),
    [
        ("NaCl", "NaCl", "s"),
        ("H2O", "H2O", "l"),
        ("CO2", "CO2", "g"),
        ("NaOH", "NaOH", "aq"),
        ("Ca(OH)2", "Ca(OH)2", "s"),
        ("(NH4)2SO4", "(NH4)2SO4", "aq"),
        ("water", "H2O", "l"),
        ("Mg", "Mg", "s"),
    ],
)
@pytest.mark.parametrize("gap", ["", " ", "   "])
@pytest.mark.parametrize(
    "prompt",
    [
        "Find the mass of 2 mol of {sample}.",
        "How many moles in 36 g of {sample}?",
        "The mass of {sample} is 36 g and M({formula}) = 18 g/mol. Find the moles.",
        "M({sample}) = 18 g/mol and n = 2 mol of {formula}. Find the mass.",
    ],
)
def test_phase_belongs_to_its_species(
    sample: str, formula: str, state: str, gap: str, prompt: str
) -> None:
    text = prompt.format(sample=f"{sample}{gap}({state})", formula=formula)
    intent = extract_chemistry_intent(text)
    assert intent is not None and intent.formula == f"{formula}({state})", text
    result = solve_chemistry(intent)
    assert result.answer_value
    if "M(" in text:
        assert result.answer_value in {"2.0 mol", "36 g"}


@pytest.mark.parametrize(
    "sample",
    [
        "H2O (impure)",
        "H2O (NaCl)",
        "H2O (l) (g)",
        "H2O (l",
        "(l)",
        "H2O (l) and M(H2O(g)) = 18 g/mol",
    ],
)
def test_unbound_or_inconsistent_species_annotations_decline(sample: str) -> None:
    assert extract_chemistry_intent(f"Find the mass of 2 mol of {sample}.") is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "left", "right", "answer"),
    [
        ("Convert 2 mol of H2O to kg.", "36.03 g", "0.03603 kg", "0.036 kg"),
        ("Convert 2 mol of H2O to mg.", "36.03 g", "36030 mg", "3.6 × 10^4 mg"),
        ("How many mmol are in 0.036 g of water?", "0.001998 mol", "1.998 mmol", "2.0 mmol"),
        ("Convert 0.036 mol of H2O to mg.", "0.6485 g", "648.5 mg", "6.5 × 10^2 mg"),
        ("Convert 2 mol of Ca(OH)2 to kg.", "148.2 g", "0.1482 kg", "0.15 kg"),
    ],
)
async def test_output_conversion_carries_the_same_value_on_both_sides(
    question: str, left: str, right: str, answer: str, thread_sympy_executor: None
) -> None:
    from app.modules.chemistry.tex import chemistry_tex
    from app.tests.behavior.cases import Case, Expect
    from app.tests.behavior.harness import route_case, saved_reply

    intent = extract_chemistry_intent(question)
    assert intent is not None
    result = solve_chemistry(intent)
    symbol = "n" if left.endswith(" mol") else "m"
    row = f"{symbol} = {left} = {right}"
    assert result.substitution[-1] == row
    assert result.answer_value == answer
    route = await route_case(Case("scaled-result", "chemistry", question, Expect(), ""))
    assert route.solved and route.instant_text
    working, marker, card = (await saved_reply(route)).partition("```answer")
    assert f"${chemistry_tex(row)}$" in working
    assert marker and "verified: true" in card
    shown = chemistry_tex(f"{symbol} = {answer}")
    assert shown and shown.partition(" = ")[2] in card.split("```")[0]


@pytest.mark.parametrize(
    ("name", "formula"),
    [
        ("water (H2O)", "H2O"),
        ("H2O (water)", "H2O"),
        ("water (H2O) (l)", "H2O(l)"),
        ("water (H2O(l))", "H2O(l)"),
        ("H2O(l) (water)", "H2O(l)"),
        ("sodium chloride (NaCl)", "NaCl"),
        ("calcium hydroxide (Ca(OH)2)", "Ca(OH)2"),
        ("magnesium (Mg)", "Mg"),
    ],
)
def test_parenthesized_alias_must_name_the_same_species(name: str, formula: str) -> None:
    for prompt in (f"How many moles are in 36 g of {name}?", f"Find the mass of 2 mol of {name}."):
        intent = extract_chemistry_intent(prompt)
        assert intent is not None and intent.formula == formula, prompt


@pytest.mark.parametrize(
    "name", ["water (H2O2)", "CO2 (oxygen)", "water(l) (H2O(g))", "Mg (impure)"]
)
def test_incompatible_alias_declines(name: str) -> None:
    assert extract_chemistry_intent(f"How many moles are in 36 g of {name}?") is None


@pytest.mark.parametrize(
    ("base", "unit", "answer"),
    [
        ("Find the mass of 2 mol of H2O", "grams", "36 g"),
        ("Find the mass of 2 mol of H2O", "kg", "0.036 kg"),
        ("Find the mass of 2 mol of H2O", "milligrams", "3.6 × 10^4 mg"),
        ("Find the amount of substance in 36 g of water", "mol", "2.0 mol"),
        ("Find the amount of substance in 36 g of water", "mmol", "2.0 × 10^3 mmol"),
    ],
)
@pytest.mark.parametrize(
    "instruction",
    [
        " and give your answer in {}.",
        ". Give the answer in {}.",
        ", express the result in {}.",
        "; report it in {}.",
        " (in {}).",
        " and write your final answer in {} to 3 significant figures.",
    ],
)
def test_unit_instructions_modify_the_single_target(
    base: str, unit: str, answer: str, instruction: str
) -> None:
    prompt = base + instruction.format(unit)
    intent = extract_chemistry_intent(prompt)
    assert intent is not None, prompt
    assert solve_chemistry(intent).answer_value == answer


@pytest.mark.parametrize(
    "prompt",
    [
        "Find the mass of 2 mol of H2O and give your answer in moles.",
        "Convert 2 mol of H2O to kg and give your answer in grams.",
        "Find the mass of 2 mol of H2O and give your answer in grams and find the pH.",
        "Find the mass of 2 mol of H2O. Give the answer in kg or grams.",
        "Find the mass of 2 mol of H2O. Give the answer in grams for NaCl.",
    ],
)
def test_unit_instruction_never_overrides_another_task_or_unit(prompt: str) -> None:
    assert extract_chemistry_intent(prompt) is None


@pytest.mark.parametrize("order", list(permutations(range(4))))
def test_output_unit_and_inputs_bind_independently(order: tuple[int, ...]) -> None:
    roles = ("find the mass", "n = 2.00 mol of water", "M = 20.0 g/mol", "give your answer in kg")
    prompt = " and ".join(roles[index] for index in order) + "."
    intent = extract_chemistry_intent(prompt)
    assert intent is not None and intent.units["answer"] == "kg", prompt
    assert solve_chemistry(intent).answer_value == "0.0400 kg"


@pytest.mark.parametrize("label", ["1.", "2)", "(3)", "(a)", "b)", "A."])
@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("Find the mass of 2 mol of H2O.", "36 g"),
        ("How many moles are in 36 g of water?", "2.0 mol"),
        ("36 g of water is how many moles?", "2.0 mol"),
    ],
)
def test_a_worksheet_label_is_no_part_of_the_question(
    label: str, question: str, answer: str
) -> None:
    intent = extract_chemistry_intent(f"{label} {question}")
    assert intent is not None
    assert solve_chemistry(intent).answer_value == answer


@pytest.mark.parametrize(
    ("question", "value"),
    [
        ("Calculate the number of moles in 48.0 g of Mg.", "1.97 mol"),
        ("What is the number of moles in 48.0 g of Mg?", "1.97 mol"),
        ("How many moles are in 48.0 g of Mg? Molar mass of Mg is 24 g/mol.", "2.0 mol"),
        (
            "How many moles are in 36.0 g of water? The molar mass of water is 18.0 g/mol.",
            "2.00 mol",
        ),
        ("How many moles are in 48.0 g of Mg? Use a molar mass of 0.024 kg/mol.", "2.0 mol"),
        ("Using molar mass, calculate the number of moles in 25.0 g of NaCl.", "0.428 mol"),
        ("Using molar mass find moles in 25.0 g of NaCl.", "0.428 mol"),
        ("Convert 36.0 g of H2O to moles using its molar mass.", "2.00 mol"),
        ("Using the molar mass of NaCl, find the number of moles in 25.0 g of NaCl.", "0.428 mol"),
        (
            "Using the molar mass of glucose (C6H12O6), find the mass of 0.500 mol of glucose.",
            "90.1 g",
        ),
        ("Find the molar mass of NaCl using the periodic table.", "58.44 g/mol"),
    ],
)
def test_a_molar_mass_is_a_given_a_method_or_the_ask(question: str, value: str) -> None:
    """A stated value is used, the method named alone keeps the table's, and neither is ever
    answered with the molar mass itself."""
    intent = extract_chemistry_intent(question)
    assert intent is not None
    assert solve_chemistry(intent).answer_value == value


@pytest.mark.parametrize(
    "extra",
    [
        "The molar mass of Na is 23 g/mol.",
        "Molar mass of Mg is 24 g/mol, or maybe 25 g/mol.",
        "Use a molar mass of 24 g/mol for Na.",
        "Use M = 24 g/mol. Use M = 25 g/mol.",
        "Use a molar mass of 24 g/L.",
        "Use the molar mass of Na.",
    ],
)
def test_an_unclear_molar_mass_declines(extra: str) -> None:
    assert extract_chemistry_intent(f"How many moles are in 48.0 g of Mg? {extra}") is None


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("How many moles are in 9.8 g of H2SO4? Show your work.", "0.10 mol"),
        ("Find the mass of 2.00 mol of H2O. Show your work.", "36.0 g"),
        ("Find the mass of 2.00 mol of H2O, showing all working.", "36.0 g"),
        ("Find the mass of 2.00 mol of sodium acetate (NaOAc).", "164 g"),
        ("How many moles are in 25 g of CaCO3? Thanks!", "0.25 mol"),
        ("How many moles are in 36 g of water? Explain why.", "2.0 mol"),
        ("How do I find the number of moles in 36 g of water?", "2.0 mol"),
        ("How do we convert 88 g of CO2 to moles?", "2.0 mol"),
        ("A chemist weighs out 10.0 g of NaCl. How many moles is this?", "0.171 mol"),
        ("You have 10 g of NaOH. How many moles do you have?", "0.25 mol"),
        ("A beaker contains 36 g of water. Find the number of moles of water.", "2.0 mol"),
        ("What mass of NaOH is needed to make 2 mol?", "80 g"),
        ("How many grams are in 0.500 mol of NaCl? Only the answer, no steps.", "29.2 g"),
        ("Find the mass of 2.00 mol of H2O. Just the answer. Thanks!", "36.0 g"),
        ("How many moles in 48 g of Mg if the molar mass is 24 g/mole?", "2.0 mol"),
        ("How many moles in 48 g of Mg if the molar mass is 24 g·mol⁻¹?", "2.0 mol"),
        ("How many moles in 48 g of Mg if the molar mass is 24 g per mol?", "2.0 mol"),
        ("How many moles in 48 g of Mg if the molar mass is 24 grams per mole?", "2.0 mol"),
        ("What is the molar mass of H2O? (H = 1.008 g/mol, O = 16.00 g/mol)", "18.02 g/mol"),
        ("Find the molar mass of CO2 given C = 12.01 g/mol and O = 16.00 g/mol.", "44.01 g/mol"),
        ("Using the periodic table, calculate the mass of 2 mol of H2O.", "36 g"),
        ("Calculate the mass of 2 mol of H2O using the periodic table.", "36 g"),
        (
            "How many moles are in 36 g of water, using atomic masses from the periodic table?",
            "2.0 mol",
        ),
        ("How many grams are in 2.5 mol of NaCl? Explain your answer.", "1.5 × 10^2 g"),
        ("A student has 50.0 g of CaCO3. How many moles does she have?", "0.500 mol"),
        ("If a student has 10 g of NaOH, how many moles are there?", "0.25 mol"),
        ("How many moles are in 44 g of CO2 gas?", "1.0 mol"),
        ("How many moles are in 44.0 g of CO2? (3 sig figs)", "1.00 mol"),
        ("How many grams of NaOH do I need for 0.5 mol?", "20 g"),
        ("Show me how to calculate the moles in 36 g of water.", "2.0 mol"),
        ("What is the molar mass of NaCl to the nearest 0.01 g/mol?", "58.44 g/mol"),
        ("What is the molar mass of CO2 using the molar masses of the elements?", "44.01 g/mol"),
        ("How many moles in 48 g of Mg? M = 24.0 g.mol-1", "2.0 mol"),
        # A lab's short names spell other symbols: read as K-H-P, KHP weighed 71 g/mol.
        ("How many moles are in 0.5105 g of KHP?", "0.002500 mol"),
        ("What is the molar mass of NaOAc?", "82.03 g/mol"),
        # Review of #3384: closings and precisions that were answered before.
        ("How many moles are in 10 g of NaCl step by step", "0.17 mol"),
        ("How many moles are in 10 g of NaCl? Show step-by-step.", "0.17 mol"),
        ("How many moles are in 10 g of NaCl? Please help", "0.17 mol"),
        ("How many moles are in 10 g of NaCl? I'm stuck.", "0.17 mol"),
        ("How many moles are in 10 g of NaCl, showing your working.", "0.17 mol"),
        ("How many moles are in 10 g of ethanol (C2H6O)?", "0.22 mol"),
        ("How many moles are in 10.0 g of NaCl? Give the correct number of sig figs.", "0.171 mol"),
        (
            "Find the mass of 2.00 mol of H2O to the correct number of significant figures.",
            "36.0 g",
        ),
        ("Find the mass of 2.00 mol of H2O, final answer only please, to 3 sig figs.", "36.0 g"),
        ("Calculate the molar mass of CaCO3, 3 sig figs.", "100.09 g/mol"),
        ("How many moles of oxygen are in 32 g? M = 32 g/mol", "1.0 mol"),
    ],
)
def test_everyday_words_around_a_conversion_keep_its_answer(question: str, answer: str) -> None:
    """Review of #3384: each of these was answered on main and read as nothing here."""
    intent = extract_chemistry_intent(question)
    assert intent is not None
    assert solve_chemistry(intent).answer_value == answer


@pytest.mark.parametrize(
    "question",
    [
        "Find the mass of 2.00 mol of H2O. Assume the sample is impure.",
        "An impure sample weighs 10 g of NaCl. How many moles is this?",
        "Half of a sample contains 10 g of NaCl. How many moles are in the whole sample?",
        "How many moles of HCl are in 50 g of a solution?",
        "How many moles are in 36 g of water if it is 50% pure?",
        "How many moles are in twice 36 g of water?",
        "How many moles of oxygen are in 36 g of water?",
        "How many moles are in 36 g of water vapour lost per day by a plant?",
        "What mass of O2 is required to make 2 mol of water?",
    ],
)
def test_a_condition_on_the_sample_still_declines(question: str) -> None:
    assert extract_chemistry_intent(question) is None


@pytest.mark.parametrize(
    ("question", "given"),
    [
        ("How many moles are in 2.5 kilograms of water?", "m = 2.5 kg = 2500 g"),
        ("How many moles are in 250 milligrams of NaCl?", "m = 250 mg = 0.250 g"),
    ],
)
def test_a_spelled_out_unit_is_written_as_its_symbol(question: str, given: str) -> None:
    intent = extract_chemistry_intent(question)
    assert intent is not None
    assert given in solve_chemistry(intent).given


@pytest.mark.parametrize(
    "question",
    [
        "How many moles of oxygen are in 32 g? M = 16 g/mol",
        "Find the mass of 2 mol of chlorine. M = 35.5 g/mol",
    ],
)
def test_an_atom_s_molar_mass_never_counts_its_gas(question: str) -> None:
    assert extract_chemistry_intent(question) is None


def test_sodium_acetate_by_its_short_name_is_the_salt() -> None:
    """Its solution is basic, pH 8.87: read as no salt, the acid's 2.88 was carded."""
    question = "What is the pH of 0.10 M {}? Ka of acetic acid = 1.8 × 10^-5"
    short = extract_chemistry_intent(question.format("NaOAc"))
    assert short == extract_chemistry_intent(question.format("sodium acetate"))
