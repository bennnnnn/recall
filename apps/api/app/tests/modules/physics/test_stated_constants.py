"""A constant the question states its own value of is solved with that value.

STEM round, 2026-12-06: "Find the de Broglie wavelength of an electron moving at 1e6 m/s. m =
9.11e-31 kg, h = 6.63e-34" was worked with h = 6.6261e-34, and its card said 7.27e-10 m; the
question's own h gives 7.28e-10 m (kofi#103). "Find the gravitational force between two 1000
kg masses 2 m apart. G = 6.67e-11" was worked with G = 6.6743e-11 (kofi#51).
"""

from __future__ import annotations

import math

import pytest

from app.modules.physics import constants
from app.modules.physics.expression import (
    evaluate,
    stated_constants,
    taking_stated,
    without_law_constants,
)
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.solver import solve_physics

_DE_BROGLIE = (
    "Find the de Broglie wavelength of an electron moving at 1e6 m/s. m = 9.11e-31 kg, h = 6.63e-34"
)
_FIELD = (
    "What is the electric field strength 0.20 m from a point charge of 8.0 pC? "
    "(k = 9.0 × 10⁹ N m²/C²)"
)
_GRAVITY = "Find the gravitational force between two 1000 kg masses 2 m apart. G = 6.67e-11"


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("G = 6.67e-11 N m²/kg²", {"G_grav": 6.67e-11}),
        ("take h = 6.6e-34 J s and c = 3e8 m/s", {"h_planck": 6.6e-34, "c_light": 3e8}),
        ("k = 9e9", {"k_e": 9e9}),
        # A value that is no rounding of a constant, or a given of another kind.
        ("G = 7e-11", {}),
        ("a 2 kg mass at 5 m/s", {}),
        ("R = 4.7 ohm", {}),
        # A sentence-final full stop after the value (review of #2896).
        ("Take G = 6.67e-11.", {"G_grav": 6.67e-11}),
        ("h = 6.63e-34.", {"h_planck": 6.63e-34}),
        ("b = 2.9e-3 m K", {"b_wien": 2.9e-3}),
        # A value near a constant under another quantity's name is that quantity (review of
        # #2896: "V = 8.3 L" read as R, "d = 3.0e8 m" as c).
        ("2 mol of an ideal gas at T = 300 K fills V = 8.3 L.", {}),
        ("a mirror d = 3.0e8 m away", {}),
        ("g = 6.67e-11", {}),
        # A unit of another kind after the value is another quantity (review of #2896).
        ("A resistor R = 8.3 Ω heats 2 mol of gas", {}),
        ("radius R = 8.3 cm", {}),
        ("a spring k = 9.0e9 N/m", {}),
        ("k = 9.0e9 N m^2/C^2", {"k_e": 9.0e9}),
        ("R = 8.31 J/mol K", {"R_gas": 8.31}),
        ("h = 6.63e-34 in this problem", {"h_planck": 6.63e-34}),
    ],
)
def test_a_stated_constant_is_read(text: str, found: dict[str, float]) -> None:
    assert stated_constants(text) == found


@pytest.mark.parametrize(
    ("question", "value", "shown"),
    [
        (_DE_BROGLIE, 6.63e-34 / (9.11e-31 * 1e6), "6.63 \\times 10^{-34}"),
        (_GRAVITY, 6.67e-11 * 1000 * 1000 / 4, "6.67 \\times 10^{-11}"),
    ],
    ids=["kofi-103", "kofi-51"],
)
def test_a_solve_works_with_the_question_s_constant(
    question: str, value: float, shown: str
) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None
    result = solve_physics(intent)
    assert math.isclose(result.quantities[0].value, value, rel_tol=1e-9)
    assert shown in result.substitutions[0]


def test_a_volume_near_r_is_worked_as_a_volume() -> None:
    """Review of #2896: "V = 8.3 L" took the place of R, and the card said 600000 Pa."""
    intent = extract_physics_intent(
        "2 mol of an ideal gas at T = 300 K fills V = 8.3 L. Find the pressure."
    )
    assert intent is not None and intent.stated_constants == {}
    result = solve_physics(intent)
    expected = 2 * constants.GAS_CONSTANT * 300 / 0.0083
    assert math.isclose(result.quantities[0].value, expected, rel_tol=1e-9)


def test_a_compton_shift_works_with_the_stated_electron_mass() -> None:
    """Review of #2896: the working showed m = 9.1e-31 kg and the card used CODATA's."""
    intent = extract_physics_intent(
        "A photon scatters off an electron at 90 degrees. Find the Compton shift. "
        "Use m = 9.1e-31 kg."
    )
    assert intent is not None
    result = solve_physics(intent)
    expected = constants.PLANCK_H / (9.1e-31 * constants.SPEED_OF_LIGHT)
    assert math.isclose(result.quantities[0].value, expected, rel_tol=1e-9)


def test_wien_s_b_is_taken_as_stated() -> None:
    with taking_stated({"b_wien": 2.9e-3}):
        assert constants.stated(constants.WIEN_B) == 2.9e-3


def test_with_no_constant_stated_the_codata_value_stands() -> None:
    question = "Find the de Broglie wavelength of an electron moving at 1e6 m/s."
    intent = extract_physics_intent(question)
    assert intent is not None and intent.stated_constants == {}
    result = solve_physics(intent)
    expected = constants.PLANCK_H / (constants.ELECTRON_MASS * 1e6)
    assert math.isclose(result.quantities[0].value, expected, rel_tol=1e-9)


def test_a_stated_constant_holds_only_inside_its_solve() -> None:
    with taking_stated({"G_grav": 6.67e-11}):
        assert evaluate("G_grav", {}) == 6.67e-11
        assert constants.stated(constants.BIG_G) == 6.67e-11
    assert evaluate("G_grav", {}) == constants.BIG_G
    assert constants.stated(constants.BIG_G) == constants.BIG_G


def test_a_fraction_of_c_is_that_fraction_whatever_c_is_stated() -> None:
    """Review of #2896: "0.99c" read with CODATA's c, divided by a stated c = 3e8, made v/c
    0.9893 and gamma 6.859; it is 7.089."""
    intent = extract_physics_intent("A spaceship moves at 0.99c. Find the Lorentz factor. c = 3e8")
    assert intent is not None
    result = solve_physics(intent)
    assert math.isclose(result.quantities[0].value, 1 / math.sqrt(1 - 0.99**2), rel_tol=1e-9)


def test_a_stated_constant_s_row_gets_its_unit() -> None:
    """pc-field: the working's row under "k = 9.0e9" is k's, in N·m²/C², not a bare number
    (``row_units._stated``)."""
    from app.modules.physics.row_units import row_units

    intent = extract_physics_intent(_FIELD)
    assert intent is not None and intent.stated_constants == {"k_e": 9.0e9}
    known = row_units(intent, [], []).known
    assert any(math.isclose(value, 9.0e9) for values in known.values() for value, _ in values)


# Physics round, 2026-12-18: a law's own constant stated beside the question was read as one
# of its quantities. "μ0 = 4πx10^-7 T m/A" read 10^-7 T as a stated field and the wire's law
# declined (the model answered 20 μT for 40 μT); h's 6.63e-34 J beside a photon's wavelength
# was a second energy the law left unused.
@pytest.mark.parametrize(
    ("question", "value"),
    [
        (
            "Magnetic field 5 cm from a long straight wire carrying 10 A? "
            "μ0 = 4π×10^-7 T m/A. Answer in μT.",
            4e-5,
        ),
        (
            "Magnetic field 5 cm from a long straight wire carrying 10 A? "
            "The permeability of free space is 4π × 10⁻⁷ T m/A.",
            4e-5,
        ),
        (
            "A solenoid 0.5 m long has 1000 turns and carries 2 A. Magnetic field inside? "
            "Use μ0 = 1.257×10^-6 T m/A.",
            1.257e-6 * 1000 * 2 / 0.5,
        ),
        (
            "What is the energy of a photon of wavelength 500 nm? "
            "h = 6.63×10^-34 J s, c = 3×10^8 m/s.",
            6.63e-34 * 3e8 / 500e-9,
        ),
        (
            "Find the de Broglie wavelength of an electron moving at 2×10^6 m/s. "
            "m = 9.11×10^-31 kg, h = 6.63×10^-34 J s.",
            6.63e-34 / (9.11e-31 * 2e6),
        ),
    ],
)
def test_a_stated_law_constant_is_no_quantity_of_the_question(question: str, value: float) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None
    assert math.isclose(solve_physics(intent).quantities[0].value, value, rel_tol=1e-3)


def test_a_constant_stated_at_another_value_still_declines() -> None:
    """μ0 written as 2 x 10^-7 is no rounding of μ0: a given of its own, never set aside."""
    question = "A wire carries 5 A. What is the magnetic field 10 cm away? μ0 = 2×10^-7 T m/A"
    assert extract_physics_intent(question) is None


@pytest.mark.parametrize(
    ("text", "left"),
    [
        ("Find B. Use μ0 = 0.000001257 T m/A.", "Find B."),
        ("Taking h = 6.63e-34 J s, find E.", "find E."),
        ("E of 500 nm? h = 6.63e-34 J s, c = 300000000 m/s.", "E of 500 nm?"),
        ("Force between them? (k = 9000000000 N·m²/C²)", "Force between them?"),
        # A particle's own charge stays: the binder reads it as that particle's.
        ("An electron through 100 V. e = 1.6e-19 C.", "An electron through 100 V. e = 1.6e-19 C."),
        ("a 2.5 m rod", "a 2.5 m rod"),
        ("Find E (h = 6.63e-34 J s, c = 300000000 m/s).", "Find E."),
        ("Using the value h = 6.63e-34 J s, find E.", "find E."),
        ("Using h = 6.63e-34 J s and c = 300000000 m/s, find E.", "find E."),
    ],
)
def test_without_law_constants_leaves_the_question(text: str, left: str) -> None:
    assert without_law_constants(text) == left


@pytest.mark.parametrize(
    "question",
    [
        "Find the frequency of light with wavelength 600 nm (c = 3 × 10^8 m/s).",
        "What is the wavelength of a 5 × 10^14 Hz wave if c = 3 × 10^8 m/s?",
        "Light from a star takes 4 years to reach us. How far is the star? (c = 3 × 10^8 m/s)",
    ],
)
def test_a_constant_that_is_the_question_s_own_quantity_is_still_read(question: str) -> None:
    """c with no other speed in the question is the wave's: with it set aside no law reads
    the question, so it is read whole, as before (review)."""
    assert extract_physics_intent(question) is not None


def test_a_stated_permittivity_is_coulomb_s_constant_too() -> None:
    """k = 1/(4πε₀): a stated ε₀ beside Coulomb's law (which reads k) is the question's k
    (review of #3133: 8.99 x 10^9 N with the table's k, for 8.94 x 10^9 N)."""
    from app.modules.physics.solver import solve_physics

    question = (
        "Two charges of 1 C each are 1 m apart. Find the force between them. ε0 = 8.9 × 10^-12 F/m"
    )
    intent = extract_physics_intent(question)
    assert intent is not None
    assert solve_physics(intent).quantities[0].value == pytest.approx(8.941e9, rel=1e-3)


def test_a_constant_read_by_its_words_and_symbol_is_set_aside_once() -> None:
    question = (
        "The speed of light in vacuum c = 300000000 m/s. A photon has a wavelength of 600 nm. "
        "Find its frequency."
    )
    assert "A photon has a wavelength of 600 nm" in without_law_constants(question)


def test_mu_0_before_a_full_stop_is_folded() -> None:
    from app.modules.physics.numbers import fold_written_mu_0

    assert "4π" not in fold_written_mu_0("carrying 10 A? μ0 = 4π × 10^-7.".replace("10^-7", "1e-7"))


@pytest.mark.parametrize(
    "question",
    [
        # Review of #3133: a question ending right after the constant's unit, on "?".
        "What is the magnetic field 5 cm from a long straight wire carrying 10 A if "
        "μ0 = 4π × 10^-7 T m/A?",
        "What is the energy of a photon of wavelength 500 nm if h = 6.63 × 10^-34 J s?",
    ],
)
def test_a_constant_stated_last_before_a_question_mark_is_set_aside(question: str) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None
    assert solve_physics(intent) is not None


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("k is 9E9", {"k_e": 9e9}),
        ("take h as 6.63e-34 J s", {"h_planck": 6.63e-34}),
        ("G equals 6.67e-11", {"G_grav": 6.67e-11}),
        ("use c: 3e8 m/s", {"c_light": 3e8}),
        ("R is 8.3 Ω", {}),
        ("g is 6.67e-11", {}),
        ("h is 6.63e-34 times as large", {}),
        ("a distance of 5 m is 9.11e-31 kg", {}),
    ],
)
def test_symbol_settings_keep_their_name_and_dimension(text: str, found: dict[str, float]) -> None:
    assert stated_constants(text) == found


def test_spoken_constant_reaches_the_calculation_and_working() -> None:
    question = (
        "Two charges +2 µC and -3 µC are 30 cm apart. What's the force between them? k is 9×10^9"
    )
    intent = extract_physics_intent(question)
    assert intent is not None and intent.stated_constants == {"k_e": 9e9}
    result = solve_physics(intent)
    assert math.isclose(result.quantities[0].value, 0.6, rel_tol=1e-10)
    assert r"9 \times 10^{9}" in result.substitutions[0]
