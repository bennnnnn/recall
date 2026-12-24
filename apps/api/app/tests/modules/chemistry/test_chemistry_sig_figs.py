# ruff: noqa: RUF003 -- answers and notes use a multiplication sign and a true minus sign.
"""Answers keep the precision their question was written in.

Each given's significant figures are read from the text: the answer takes the fewest, kept
between two and four. A typed value is echoed as typed, a pH has as many decimals as its data
have figures, a sum of givens keeps their decimal places, and a molar mass stays at full
precision until the answer.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.schemas import ChemistryIntent
from app.modules.chemistry.sig_figs import _forms, as_written, decimals_of, figures_of
from app.modules.chemistry.solvers import solve_chemistry
from app.modules.chemistry.solvers.display import num, p_value
from app.modules.chemistry.solvers.types import ChemistryResult


def _solve(question: str) -> ChemistryResult:
    intent = extract_chemistry_intent(question)
    assert intent is not None, question
    return solve_chemistry(intent)


@pytest.mark.parametrize(
    ("literal", "figures", "decimals"),
    [
        ("0.0050", 2, 4),
        ("1.10", 3, 2),
        ("200", 3, 0),
        ("4.50", 3, 2),
        ("1.8e-5", 2, 1),
        ("-0.76", 2, 2),
        ("0", 1, 0),
    ],
)
def test_a_typed_number_has_its_figures_and_places(
    literal: str, figures: int, decimals: int
) -> None:
    assert figures_of(literal) == figures
    assert decimals_of(literal) == decimals


@pytest.mark.parametrize(
    ("literal", "shown"),
    [("1.80e-5", "1.80 × 10^-5"), ("2.5E4", "2.5 × 10^4"), ("0.02370", "0.02370")],
)
def test_a_typed_number_is_shown_as_typed(literal: str, shown: str) -> None:
    assert as_written(literal) == shown


def test_a_typed_value_keeps_its_trailing_zero() -> None:
    result = _solve("Find ΔG° for a cell with n = 2 and E° = 1.10 V.")
    assert result.given == ("n = 2 mol e-", "E°cell = 1.10 V")
    assert result.answer == "ΔG° = -212 kJ/mol"
    kp = _solve("Convert Kc to Kp: Kc=0.02370 at T=298 K for N2 + H2 -> NH3")
    assert kp.given[0] == "Kc = 0.02370"


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        # One significant figure is raised to the two-figure floor.
        ("How many moles of H2O from 4 mol H2 in H2 + O2 -> H2O?", "n(H2O) = 4.0 mol H2O"),
        # Six figures are cut to the four-figure ceiling.
        ("How many moles are in 36.0400 g of H2O?", "n(H2O) = 2.001 mol"),
        (
            "Find the freezing point depression when i=1, Kf=1.86, and molality=0.500",
            "ΔTf = 0.930 °C",
        ),
    ],
    ids=["floor", "ceiling", "count-does-not-limit"],
)
def test_the_answer_has_the_fewest_figures_of_the_measured_givens(
    question: str, answer: str
) -> None:
    assert _solve(question).answer == answer


def test_a_celsius_reading_has_the_figures_of_its_kelvin_value() -> None:
    # 25 °C is 298 K, three figures, so 760 − 23.8 mmHg shows as 736, not 740.
    result = _solve("Gas collected over water at 25 °C with total pressure=760 mmHg")
    assert result.answer == "Pdry = 736 mmHg"


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        # 50.00 kJ is stored as 50000 J and 25 °C as 298.15 K: the kelvin reading's three
        # figures still limit the answer, not just the 1.000e10 that matched as typed.
        ("Arrhenius: A = 1.000e10 s^-1, Ea = 50.00 kJ/mol, T = 25 °C. Find k.", "k = 17.4 s⁻¹"),
        ("Arrhenius: A = 1.000e10 s^-1, Ea = 50.00 kJ/mol, T = 298.0 K. Find k.", "k = 17.22 s⁻¹"),
        # 152 mmHg is stored in atm; its three figures carry over.
        ("Find Kp for CaCO3(s) -> CaO(s) + CO2(g) when P(CO2)=152 mmHg", "Kp = 0.200"),
    ],
)
def test_a_converted_given_keeps_the_figures_it_was_typed_with(question: str, answer: str) -> None:
    assert _solve(question).answer == answer


def test_a_number_that_ends_a_sentence_keeps_its_figures() -> None:
    # "1.8e-10." is 1.8e-10 and a full stop, not 1.8 and a stray "e-10".
    result = _solve("Ksp = 1.8e-10. Find the molar solubility for AgCl(s) -> Ag+ + Cl-.")
    assert result.answer == "s = 1.3 × 10^-5 mol/L"


def test_one_value_typed_two_ways_is_limited_by_both() -> None:
    intent = extract_chemistry_intent("Cell potential: cathode = 0.80 V, anode = 0.8 V")
    assert intent is not None
    # The anode's one decimal place limits the difference; neither 0.8 is echoed as the other.
    assert intent.decimals == 1
    assert intent.written == {}
    assert solve_chemistry(intent).answer == "E°cell = 0.0 V"


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        # The item's "1" is no given: 1.00 mol over 0.500 L keeps three figures, not 2.0.
        ("1) What is the molarity of 1.00 mol NaCl in 0.500 L?", "c = 2.00 mol/L"),
        ("(1) What is the molarity of 1.00 mol NaCl in 0.500 L?", "c = 2.00 mol/L"),
        ("2. What is the molarity of 2.00 mol NaCl in 0.500 L?", "c = 4.00 mol/L"),
        # A line's own number on a later line is one too.
        ("Homework\n1) What is the molarity of 1.00 mol NaCl in 0.500 L?", "c = 2.00 mol/L"),
        # A measured value first in the line still limits: 1 mol has one figure.
        ("1 mol of NaCl is dissolved in 0.500 L. What is the molarity?", "c = 2.0 mol/L"),
    ],
)
def test_a_number_naming_the_item_never_limits_the_answer(question: str, answer: str) -> None:
    assert _solve(question).answer == answer


def test_a_decimal_opening_a_wrapped_line_is_still_a_given() -> None:
    # Photo text wraps: "1.8e-5." starts its line and ends a sentence, yet it is data.
    forms = _forms("The acid has a dissociation constant of\n1.8e-5. What is the pH of 0.10 M?")
    assert forms[1.8e-5] == ["1.8e-5"]


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        (
            "25.00 mL of HCl is titrated with 0.1000 M NaOH and it takes 32.45 mL to reach "
            "the endpoint. What is the concentration of HCl?",
            "c₂ = 0.1298 mol/L",
        ),
        (
            "25.0 mL of 0.200 M HCl is diluted to 100.0 mL. What is the new concentration?",
            "c2 = 0.0500 mol/L",
        ),
    ],
    ids=["titration", "dilution"],
)
def test_a_card_has_the_figures_of_the_data(question: str, answer: str) -> None:
    assert _solve(question).answer == answer


def test_a_coefficient_never_limits_a_measured_value_equal_to_it() -> None:
    # The equation's 2s are counts; the 2.00 g of hydrogen has three figures.
    result = _solve("2 H2 + O2 -> 2 H2O. How many grams of water form from 2.00 g of H2?")
    assert result.answer == "m(H2O) = 17.9 g"


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("Find pH when [H+] = 2.5 × 10^-4", "pH = 3.60"),
        ("Find the strong acid pH of 0.0010 M HCl", "pH = 3.00"),
        ("Find the strong base pH of 0.010 M NaOH", "pH = 12.00"),
        ("Find pH when pOH = 3.25", "pH = 10.75"),
        ("Find buffer pH with pKa=4.756, [A-]=0.20 and [HA]=0.10", "pH = 5.06"),
        ("Find the pKa if Ka = 1.8 × 10^-5", "pKa = 4.74"),
    ],
)
def test_a_logarithm_has_as_many_places_as_its_data_have_figures(
    question: str, answer: str
) -> None:
    assert _solve(question).answer == answer


def test_a_concentration_from_a_ph_has_as_many_figures_as_the_ph_has_places() -> None:
    assert _solve("Find [H+] when pH = 4.50").answer == "[H+] = 3.2 × 10^-5 mol/L"


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("Find the cell potential when cathode=0.34 V and anode=-0.76 V", "E°cell = 1.10 V"),
        (
            "Find the formation enthalpy for H2 + Cl2 -> 2HCl when ΔHf(HCl)=-92.3 kJ/mol",
            "ΔH° = -184.6 kJ/mol",
        ),
        # The multipliers are whole numbers, so only the enthalpies' places count.
        (
            "Use Hess's law: ΔH1=-200.5 kJ, multiplier1=1, ΔH2=50.25 kJ, multiplier2=2",
            "ΔH = -100.0 kJ",
        ),
        # Terms that cancel leave zero, never the float's noise.
        (
            "Use Hess's law: ΔH1=30000.3 kJ, multiplier1=1, ΔH2=-10000.1 kJ, multiplier2=3",
            "ΔH = 0.0 kJ",
        ),
        (
            "Use Hess's law: ΔH1=30000.300000 kJ, multiplier1=1, "
            "ΔH2=-10000.100000 kJ, multiplier2=3",
            "ΔH = 0.000000 kJ",
        ),
        # A sum that is truly tiny is not zero.
        (
            "Find the cell potential when cathode=0.0000000008 V and anode=0.00000000034 V",
            "E°cell = 0.00000000046 V",
        ),
        # Its own two figures show, just under a power of ten too.
        ("Find the cell potential when cathode=0.8 V and anode=-0.15 V", "E°cell = 0.95 V"),
        # Rounding up to 1.0 is two figures already.
        ("Find the cell potential when cathode=0.8 V and anode=-0.196 V", "E°cell = 1.0 V"),
        ("Find the cell potential when cathode=0.5 V and anode=-0.495 V", "E°cell = 1.0 V"),
        (
            "Find the formation enthalpy for C3H8 + 5O2 -> 3CO2 + 4H2O when "
            "ΔHf(C3H8)=-30000.3 kJ/mol, ΔHf(CO2)=-10000.1 kJ/mol, ΔHf(H2O)=0.0 kJ/mol",
            "ΔH° = 0.0 kJ/mol",
        ),
        ("Use Dalton's law: P(N2)=0.7 atm and P(O2)=0.295 atm", "Ptotal = 1.0 atm"),
        (
            "A mixture contains He at 0.4 atm and Ne at 76 mmHg. What is the total pressure?",
            "Ptotal = 0.5 atm",
        ),
        # One value, however its power of ten is typed.
        ("Find the cell potential when cathode=0.3456 V and anode=-0.7655 V", "E°cell = 1.1111 V"),
        (
            "Find the cell potential when cathode=3.456e-1 V and anode=-7.655e-1 V",
            "E°cell = 1.1111 V",
        ),
        # The multipliers a reaction gives (1/3 and -1) cancel exactly too.
        (
            "Use Hess's law: 3C + 3O2 -> 3CO2, ΔH=30000.3 kJ; CO + 0.5O2 -> CO2, "
            "ΔH=10000.1 kJ. Find ΔH for C + 0.5O2 -> CO",
            "ΔH = 0.0 kJ",
        ),
        ("Find the cell potential when cathode=0.00 V and anode=0.00 V", "E°cell = 0.00 V"),
        # An element's zero is exact.
        ("Find the cell potential when cathode=0.34 V and anode=0 V", "E°cell = 0.34 V"),
        # Never under two figures by rounding, and one value however its terms were typed.
        ("Find the cell potential when cathode=0.8 V and anode=0.34 V", "E°cell = 0.46 V"),
        ("Find the cell potential when cathode=0.8 V and anode=0.75 V", "E°cell = 0.05 V"),
        ("Find the cell potential when cathode=0.80 V and anode=0.75 V", "E°cell = 0.05 V"),
        ("Find the cell potential when cathode=0.80 V and anode=0.80 V", "E°cell = 0.00 V"),
    ],
)
def test_a_sum_of_givens_keeps_their_fewest_decimal_places(question: str, answer: str) -> None:
    assert _solve(question).answer == answer


def test_a_table_cell_potential_keeps_the_tables_hundredths() -> None:
    result = _solve("Find the galvanic cell for Al and Cu")
    assert result.answer.startswith("E°cell = 2.00 V\n")
    assert result.given == ("Al E° = -1.66 V", "Cu E° = 0.34 V")


def test_a_molar_mass_stays_full_precision_until_the_answer() -> None:
    # 4.000 / 2.016 × 18.015 is 35.74 g; rounding to 2.02 and 18.02 first gave 35.68 g.
    water = _solve("How many grams of water are produced from 4.000 g of H2 in 2H2 + O2 -> 2H2O?")
    assert water.answer == "m(H2O) = 35.74 g"
    assert water.substitution[-1] == "m(H2O) = 1.9841 mol × 18.015 g/mol = 35.74 g"
    excess = _solve(
        "In 2H2 + O2 -> 2H2O, 10.00 g of H2 reacts with 64.00 g of O2. Find the limiting reagent."
    )
    assert "excess H2 = (4.9603 mol − 4.0003 mol) × 2.016 g/mol = 1.935 g" in excess.substitution
    assert _solve("What is the molar mass of H2SO4?").answer == "M(H2SO4) = 98.07 g/mol"


def test_numbers_outside_a_solve_keep_the_default_format() -> None:
    assert num(2.0) == "2"
    assert p_value(4.7447) == "4.745"


@pytest.mark.parametrize(
    "written",
    [{"1.0": "<b>1</b>"}, {"1.0": "1 kg"}, {"1.0": "1" * 33}],
    ids=["markup", "unit", "too-long"],
)
def test_written_holds_only_a_number_as_typed(written: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        ChemistryIntent(kind="amounts", chemistry_op="molar_mass", formula="H2O", written=written)


def test_a_long_literal_is_not_recorded() -> None:
    intent = extract_chemistry_intent(
        "How many moles are in 36.000000000000000000000000000001 g of H2O?"
    )
    assert intent is not None
    assert intent.written == {}
    ChemistryIntent.model_validate(intent.model_dump())


@pytest.mark.parametrize(
    ("question", "rows", "answer"),
    [
        # 2026-11-06: "4.0 × 18.015 = 71" looked wrong, and the student's "isn't it 72?" was
        # conceded. A value carried into the next line keeps two figures past the answer's.
        (
            "how many grams of water are made when 8 g of hydrogen gas reacts with enough oxygen",
            (
                "n(H2) = 8 g / 2.016 g/mol = 3.968 mol",
                "m(H2O) = 3.968 mol × 18.015 g/mol = 71 g",
            ),
            "m(H2O) = 71 g",
        ),
        (
            "10 g of H2 and 64 g of O2 react to form water. which is the limiting reactant and "
            "how much water forms",
            (
                "n(H2) = 10 g / 2.016 g/mol = 4.960 mol",
                "excess H2 = (4.960 mol − 4.000 mol) × 2.016 g/mol = 1.9 g",
            ),
            "Limiting reagent = O2; 72 g H2O",
        ),
    ],
)
def test_a_carried_value_keeps_figures_past_the_answer(
    question: str, rows: tuple[str, ...], answer: str
) -> None:
    result = _solve(question)
    assert all(row in result.substitution for row in rows), result.substitution
    assert result.answer == answer


def test_an_elements_zero_enthalpy_never_cuts_the_answer() -> None:
    """An element's formation enthalpy is zero by definition, exact: -393.5 stays -393.5."""
    question = (
        "Find the formation enthalpy for C + O2 -> CO2 when ΔHf(CO2)=-393.5 kJ/mol, "
        "ΔHf(C)=0 kJ/mol, ΔHf(O2)=0 kJ/mol"
    )
    assert "-393.5" in _solve(question).answer


def test_a_sums_working_keeps_a_figure_past_its_card() -> None:
    result = _solve("Find the cell potential when cathode=0.8 V and anode=0.3456 V")
    assert result.answer == "E°cell = 0.45 V"
    assert "0.454" in str(result.unrounded)
