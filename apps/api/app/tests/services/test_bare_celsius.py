import pytest

from app.services.text.bare_celsius import with_celsius_marked


@pytest.mark.parametrize(
    ("question", "marked"),
    [
        ("An ideal gas occupies 2.00 L at 25 C. What volume at 50 C?", "at 25 °C"),
        ("A kettle heats 1.5 kg of water from 20 C to 100 C.", "from 20 °C to 100 °C"),
        ("What is the pH at 40C?", "at 40 °C"),
        ("E° = 0.10 V, Q = 1.0e-10 at 80 C. Find E.", "at 80 °C"),
        ("The sample is 25 C. What is it in kelvin?", "is 25 °C"),
        ("Water at 0 C freezes.", "at 0 °C"),
        ("22.4 L of H2 at 1 atm and 0 C", "and 0 °C"),
        ("A current of 2 A heats a wire from 20 C to 60 C.", "from 20 °C to 60 °C"),
        ("T = 25 C, P = 1 atm, n = 2 mol. Find V.", "T = 25 °C"),
        ("T1 = 20 C and T2 = 50 C", "T2 = 50 °C"),
        # "electric" names a charge topic; the water it warms makes the range a temperature's.
        (
            "A 2 kW electric kettle raises 1 kg of water from 20 C to 100 C. How long?",
            "from 20 °C to 100 °C",
        ),
    ],
)
def test_a_bare_c_in_a_temperature_s_place_is_celsius(question: str, marked: str) -> None:
    assert marked in with_celsius_marked(question)


@pytest.mark.parametrize(
    "question",
    [
        "A charge of 5 C moves through a potential difference of 12 V. Find the work.",
        "A current of 2 A flows for 10 s. Q = 20 C. How many electrons?",
        "Q = 965 C passes through molten NaCl. Mass of Na?",
        "Two charges of 3 C and 4 C are 2 m apart. Find the force.",
        "A capacitor stores 0.5 C at 12 V. Capacitance?",
        "A 2 C point charge sits 0.3 m away.",
        "How many atoms are in 12 g of C?",
        "Carbon-12: 6 protons in 12C.",
        "Carbon consists of 12C (98.89%) and 13C (1.11%). Average atomic mass?",
        "A gas sample of 14C decays with a half-life of 5730 years.",
        "Ccal = 200 J/C",
        "A particle of 2 C moves at 3 m/s perpendicular to a 0.5 T magnetic field.",
        "Two particles of 3 C and 4 C are 2 m apart. Find the force.",
        "Find the energy of 2 C moved across a potential difference of 5 V.",
        "A body of 2 C in a uniform field of 100 N/C.",
        "A 2 C particle moves at 3 m/s at 30 degrees to a 0.5 T magnetic field.",
        "A capacitor is charged to 0.5 C at 12 V. Find its capacitance.",
        "A conductor is charged to 4 C at a potential of 100 V.",
        "A capacitor reaches 0.02 C at 10 V.",
        "E°cell = 1.10 V. Find the work done when 2 C moves through the cell.",
        "Heat 2 kg of water from 20 °C to 30 °C? A. 20 B. 84 C. 100 D. 200",
        "Which is right?\nB) 84\nC) 100",
        # A range of charges in a question about charge, with no temperature in view.
        "A capacitor's charge changes from 2 C to 6 C in 2 s. What is the current?",
        "A capacitor (C = 4 μF) has its charge go from 2 C to 6 C in 2 s. Current?",
    ],
)
def test_a_bare_c_of_charge_or_carbon_stays(question: str) -> None:
    assert with_celsius_marked(question) == question
