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
from app.modules.physics.expression import evaluate, stated_constants, taking_stated
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.solver import solve_physics

_DE_BROGLIE = (
    "Find the de Broglie wavelength of an electron moving at 1e6 m/s. m = 9.11e-31 kg, h = 6.63e-34"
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
