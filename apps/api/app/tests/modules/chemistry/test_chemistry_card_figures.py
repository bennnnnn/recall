# ruff: noqa: RUF003 -- questions write −.
"""The model's own card on a chemistry turn rounds to the question's data (chemistry round,
2026-12-02)."""

from __future__ import annotations

import pytest

from app.modules.chemistry.card_figures import card_precision, stated_values
from app.services.stem.rounding_rule import Precision, number_latex


@pytest.mark.parametrize(
    ("question", "value", "places", "unit", "shown"),
    [
        # Three figures of data, by mass.
        ("How many grams of Fe2O3 form from 10.0 g of iron?", 14.2973, 2, "g", "14.3"),
        # Two figures: 2.5 mol.
        ("What is the mass of 2.5 mol of calcium carbonate?", 250.225, 2, "g", "250"),
        # 25.0 °C is 298.2 K and 745 mmHg three figures.
        ("0.500 g occupies 0.255 L at 25.0 °C and 745 mmHg. Molar mass?", 48.937, 2, "", "48.9"),
        # A percentage is a share, never a limit: 0.0346 min^-1 gives three figures.
        ("k = 0.0346 min^-1. How long until 75% is used up?", 40.066, 2, "min", "40.1"),
        # A difference of the givens keeps the fewest decimal places: 755 − 23.8.
        ("Total pressure 755 mmHg, water vapour 23.8 mmHg. Dry gas?", 731.2, 1, "mmHg", "731"),
        # A sum through Hess's law, the unit written once: one decimal place.
        (
            "ΔHf: CH4 −74.8, CO2 −393.5, H2O(l) −285.8 kJ/mol. Find ΔH of combustion.",
            -890.3,
            1,
            "kJ/mol",
            "-890.3",
        ),
        # A potential corrected through a logarithm keeps the potential's places.
        ("Zn|Zn2+(0.010 M)||Cu2+(1.0 M)|Cu, E°cell = 1.10 V. Ecell?", 1.1592, 3, "V", "1.16"),
        # A product's mass far from the mass given is no correction of it.
        ("What mass of P4O10 forms from 6.20 g of P4?", 14.2062, 2, "g", "14.2"),
        # A constant in powers of ten is data: two figures.
        ("The Ksp of AgBr is 5.0 × 10^-13. Molar solubility?", 7.0711e-7, 9, "M", None),
    ],
)
def test_a_card_rounds_to_the_data(
    question: str, value: float, places: int, unit: str, shown: str | None
) -> None:
    precision = card_precision(question, value, places, unit)
    assert precision is not None
    if shown is None:
        assert precision.figures == 2
    else:
        assert number_latex(value, precision) == shown


@pytest.mark.parametrize(
    "question",
    [
        "Balance C4H10 + O2 -> CO2 + H2O",  # coefficients are counts
        "How many alpha particles does thorium-232 emit on its way to lead-208?",
        "In which group is an element with 2 valence electrons?",
    ],
)
def test_a_question_that_measured_nothing_leaves_the_rule(question: str) -> None:
    assert stated_values(question) == ()
    assert card_precision(question, 12.345, 3, "") is None


@pytest.mark.parametrize(
    ("question", "value", "places", "unit", "shown"),
    [
        # A constant in powers of ten is no term of a sum: [HA] ≈ 0.200 M, never 0 M (review).
        ("0.200 M acetic acid, Ka = 1.8 × 10^-5. [HA] at equilibrium?", 0.200, 3, "M", "0.200"),
        # "1 mol" defines; the 2.00 mol measured gives three figures, never 2 (review).
        ("ΔH = -393.5 kJ for 1 mol C. Heat from 2.00 mol C?", -787.0, 1, "kJ", "-787"),
    ],
)
def test_what_defines_or_is_tiny_never_limits(
    question: str, value: float, places: int, unit: str, shown: str
) -> None:
    precision = card_precision(question, value, places, unit)
    assert precision is not None
    assert number_latex(value, precision) == shown


def test_a_celsius_card_keeps_the_one_rule() -> None:
    """A boiling point is water's 100 °C moved by 0.256 °C: 100.26 °C, never 100 °C."""
    assert (
        card_precision("0.500 m glucose, Kb = 0.512 °C/m. Boiling point?", 100.256, 3, "°C") is None
    )


def test_a_change_far_from_a_given_is_no_correction_of_it() -> None:
    """Compressed from 2.0 L to 1.5 L, 1.000 atm becomes 1.33 atm by the data's two figures,
    1.3 atm, never four figures for being "near" 1.000 (review of #2706)."""
    question = "A gas at 1.000 atm occupies 2.0 L. It is compressed to 1.5 L. New pressure?"
    precision = card_precision(question, 1.33333, 5, "atm")
    assert precision is not None
    assert number_latex(1.33333, precision) == "1.3"


@pytest.mark.parametrize(
    ("question", "value", "places", "unit", "shown"),
    [
        # Hess's law with the card in kJ and the givens in kJ/mol: still their sum.
        ("ΔHf: CH4 −74.8, CO2 −393.5, H2O(l) −285.8 kJ/mol. ΔH?", -890.3, 1, "kJ", "-890.3"),
        # A sum that cancels to a sliver of its terms is a coincidence, never the sum.
        (
            "Dissolve 5.22 g of A and 24.9 g of B in 100 g of water. Mass of C?",
            4.8226,
            2,
            "g",
            "4.82",
        ),
        # "25 degrees C" is 298 K, three figures: 745 mmHg and 0.500 g keep three.
        ("0.500 g at 25 degrees C and 745 mmHg in 0.255 L. Molar mass?", 48.92, 2, "", "48.9"),
        # 0.34 V and −0.76 V make 1.10 V: their places, never two figures' 1.1 V.
        ("E°(Cu2+/Cu) = +0.34 V and E°(Zn2+/Zn) = −0.76 V. E°cell?", 1.1, 2, "V", "1.10"),
    ],
)
def test_the_review_s_cases(
    question: str, value: float, places: int, unit: str, shown: str
) -> None:
    precision = card_precision(question, value, places, unit)
    assert precision is not None
    assert number_latex(value, precision) == shown


def test_a_ph_is_no_measured_figure() -> None:
    assert [given.value for given in stated_values("pH 3.50, a volume of 250.0 mL")] == [250.0]


def test_a_celsius_reading_counts_its_kelvin_figures() -> None:
    """25.0 °C is 298.2 K, four figures: with 1.000 L the card keeps four, never three."""
    precision = card_precision("1.000 L of gas at 25.0 °C. Find something.", 12.3456, 4, "")
    assert precision is not None and precision.figures == 4


@pytest.mark.parametrize(
    "question",
    [
        "100.0 g of water (c = 4.184 J/g°C) rises by 6.5 °C. How much heat did it absorb?",
        "100.0 g of water (c = 4.184 J/g°C) has ΔT = 6.5 °C. How much heat did it absorb?",
        "100.0 g of water (c = 4.184 J/g°C) is heated through 6.5 °C. Find the heat.",
    ],
)
def test_a_temperature_change_in_celsius_counts_its_own_figures(question: str) -> None:
    """A change of 6.5 °C is 6.5 K, two figures; counted as a kelvin reading (279.7 K) it gave
    the card four (chemistry round 2, 2026-12-02)."""
    precision = card_precision(question, 2719.6, 1, "J")
    assert precision is not None and precision.figures == 2


def test_a_change_added_to_a_reading_limits_nothing() -> None:
    """25.0 °C heated by 50 °C is 348.2 K, a sum that keeps the reading's places: three
    figures from 2.00 L, never the change's two (review of #2743)."""
    question = (
        "A gas at 25.0 °C occupies 2.00 L. It is heated by 50 °C at constant pressure. "
        "Find the final volume."
    )
    precision = card_precision(question, 2.3355, 4, "L")
    assert precision is not None and precision.figures == 3


def test_a_celsius_reading_beside_a_change_still_counts_its_kelvin_figures() -> None:
    question = "A gas at 25.0 °C and 1.000 atm fills 2.000 L, then is heated by 5 °C. Find n."
    precision = card_precision(question, 0.08, 2)
    assert precision is not None and precision.figures == 4


@pytest.mark.parametrize(
    ("question", "value", "unit", "precision"),
    [
        # A change in kelvin counts as written, beside a reading too (review of #2743).
        (
            "A gas at 298.15 K: its temperature rises by 6.5 K. What is the final temperature?",
            304.65,
            "K",
            Precision(places=1),
        ),
        (
            "100.0 g of water at 25.0 °C (c = 4.184 J/g°C) rises by 6.5 K. Find q.",
            2719.6,
            "J",
            Precision(figures=2),
        ),
    ],
)
def test_a_change_in_kelvin_counts_as_written(
    question: str, value: float, unit: str, precision: Precision
) -> None:
    assert card_precision(question, value, 2, unit) == precision


@pytest.mark.parametrize(
    ("question", "value", "places", "unit", "shown"),
    [
        # All the limiting reagent reacts: 0.15 is a given, though 3 x 0.2 - 3 x 0.15 is too.
        ("0.2 mol AgNO3 reacts with 0.15 mol NaCl. Moles of AgCl?", 0.15, 2, "mol", "0.15"),
        ("0.6 mol AgNO3 reacts with 0.45 mol NaCl. Moles of AgCl?", 0.45, 2, "mol", "0.45"),
        ("2.0 mol H2 reacts with 1.25 mol Cl2. Moles of H2 used?", 1.25, 2, "mol", "1.25"),
        # A real difference keeps two figures: 0.05 mol left is never 0.1 mol.
        ("0.2 mol AgNO3 reacts with 0.15 mol NaCl. AgNO3 left?", 0.05, 2, "mol", "0.05"),
        ("Cathode 0.8 V, anode 0.34 V. E°cell?", 0.46, 2, "V", "0.46"),
        # One the fewest places write in full keeps them.
        ("Cathode 0.8 V, anode 0.3 V. E°cell?", 0.5, 1, "V", "0.5"),
        # A given in kJ/mol carded in kJ keeps its place beside the elements' 0 kJ/mol.
        (
            "ΔHf: H2O(l) = −285.8 kJ/mol, H2 = 0 kJ/mol, O2 = 0 kJ/mol. ΔH?",
            -285.8,
            1,
            "kJ",
            "-285.8",
        ),
        # A given is shown as typed, whatever its size: no zero added, no figure lost.
        ("Cathode 0.80 V, anode 0.4 V. E°cell?", 0.4, 1, "V", "0.4"),
        ("6 mol of A reacts with 3 mol of B. A left?", 3.0, 0, "mol", "3"),
        # An element's zero is exact in a sum too.
        (
            "ΔHf: H2O(l) = −285.8 kJ/mol, H2 = 0 kJ/mol, O2 = 0 kJ/mol. ΔH?",
            -571.6,
            1,
            "kJ",
            "-571.6",
        ),
        (
            "ΔHf: H2O = −285.83 kJ/mol, H2 = 0.00 kJ/mol, O2 = 0.00 kJ/mol. ΔH?",
            -571.66,
            2,
            "kJ",
            "-571.66",
        ),
        # An amount multiplied the enthalpy, so its two figures limit the heat.
        (
            "ΔHf: H2O(l) = −285.8 kJ/mol, H2 = 0 kJ/mol, O2 = 0 kJ/mol. "
            "Heat released forming 0.50 mol of H2O?",
            -142.9,
            1,
            "kJ",
            "-140",
        ),
        (
            "ΔHf: H2O(l) = −285.8 kJ/mol, H2 = 0 kJ/mol, O2 = 0 kJ/mol. "
            "Heat released forming 0.500 mol of H2O?",
            -142.9,
            1,
            "kJ",
            "-143",
        ),
        # The temperature the table is at multiplies nothing.
        (
            "Standard enthalpies of formation at 25 °C: H2O(l) = −285.8 kJ/mol, "
            "H2 = 0 kJ/mol, O2 = 0 kJ/mol. Find ΔH° for 2H2 + O2 → 2H2O.",
            -571.6,
            1,
            "kJ",
            "-571.6",
        ),
        (
            "ΔHf: H2O(l) = −285.80 kJ/mol, H2 = 0 kJ/mol, O2 = 0 kJ/mol. ΔH?",
            -285.8,
            2,
            "kJ",
            "-285.80",
        ),
        ("E°(Zn2+/Zn) = −0.763 V and E°(H+/H2) = 0 volts. E°cell?", 0.763, 3, "V", "0.763"),
        # Equal to a given but limited by another: no zeros the 1.5 mol does not support.
        (
            "CH4 + 2O2 -> CO2 + 2H2O. 1.5 mol CH4 burns with 3.000 mol O2. Moles of H2O?",
            3.0,
            3,
            "mol",
            "3.0",
        ),
        ("6 mol of A reacts with 3.00 mol of B. Moles of C?", 3.0, 2, "mol", "3.0"),
        # A tiny given is written in full, as typed.
        (
            "0.00031486 mol AgNO3 reacts with 0.00015743 mol NaCl. Moles of AgCl?",
            0.00015743,
            8,
            "mol",
            "0.00015743",
        ),
        # A molar mass in g/mol is no mass in g.
        ("Mass of 2.0 mol of A with molar mass 40.123 g/mol?", 80.246, 3, "g", "80"),
        # 0 °C is a reading, however it is spelled.
        ("2.4560 L of N2 at 0 degrees C and 1.0000 atm. Moles?", 0.10958, 5, "mol", "0.110"),
        # More digits than the data has still round to two.
        ("0.20 mol A reacts with 0.45 mol B. Moles of C?", 0.1523, 4, "mol", "0.15"),
    ],
)
def test_a_card_never_rounds_under_two_figures(
    question: str, value: float, places: int, unit: str, shown: str
) -> None:
    """0.15 mol of AgCl was carded 0.2 mol (the owner's chat, 2026-12-24)."""
    precision = card_precision(question, value, places, unit)
    assert precision is not None
    assert number_latex(value, precision) == shown


def test_a_molar_mass_is_never_the_mass_itself() -> None:
    """1.0 mol at 40.000 g/mol is 40 g, by the 1.0 mol's two figures, never 40.000 g."""
    precision = card_precision("Mass of 1.0 mol of A with molar mass 40.000 g/mol?", 40.0, 3, "g")
    assert precision is not None and precision.figures == 2
