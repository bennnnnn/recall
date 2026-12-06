"""Physics' notation for the shared expression evaluator: its constants and its numbers.

The evaluator is ``services.law_binding.expression``; a physics expression may name the
constants below, and its substitution prints a value with the figures the user wrote.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace

from app.modules.physics.constants import (
    BIG_G,
    BOHR_RADIUS,
    BOLTZMANN,
    COULOMB_K,
    ELECTRON_MASS,
    ELEMENTARY_CHARGE,
    EPSILON_0,
    GAS_CONSTANT,
    HBAR,
    MU_0,
    PLANCK_H,
    RYDBERG,
    SPEED_OF_LIGHT,
    STEFAN_BOLTZMANN,
    WIEN_B,
    stated,
    stating,
)
from app.modules.physics.display import latex_given
from app.services.law_binding import expression as _shared
from app.services.law_binding.expression import ExpressionError, Notation, parse

__all__ = [
    "PHYSICS_NOTATION",
    "ExpressionError",
    "evaluate",
    "parse",
    "stated_constants",
    "taking_stated",
    "to_latex",
]

# Physical constants by the name an expression uses, with the symbol the
# formula shows. The values are ``physics.constants`` (CODATA via Pint).
PHYSICS_NOTATION = Notation(
    constants={
        "mu_0": (MU_0, r"\mu_0"),
        "epsilon_0": (EPSILON_0, r"\varepsilon_0"),
        "k_e": (COULOMB_K, "k_e"),
        "G_grav": (BIG_G, "G"),
        "h_planck": (PLANCK_H, "h"),
        "c_light": (SPEED_OF_LIGHT, "c"),
        "e_charge": (ELEMENTARY_CHARGE, "e"),
        "m_e": (ELECTRON_MASS, "m_e"),
        "R_gas": (GAS_CONSTANT, "R"),
        "k_B": (BOLTZMANN, "k_B"),
        "hbar": (HBAR, r"\hbar"),
        "R_inf": (RYDBERG, r"R_\infty"),
        "a_0": (BOHR_RADIUS, "a_0"),
        "sigma": (STEFAN_BOLTZMANN, r"\sigma"),
    },
    number=latex_given,
)


# A question's own value of a constant: "h = 6.63e-34", "G = 6.67 x 10^-11" (folded to
# 6.67e-11 or written out), after a name. A full stop after the number ends a sentence.
_STATED = re.compile(
    r"(?<![\w.])([^\W\d]\w{0,8})\s*(?:=|≈)\s*(\d+(?:\.\d+)?(?:e[-+]?\d+)?)(?!\d|\.\d)"
)
# How near the constant a stated value must be to be its value: a rounding of it (6.63e-34
# for 6.62607e-34 is 0.06% off, 3e8 for c 0.07%), never another quantity.
_STATED_REACH = 0.01
# The names each constant goes by in a question, by the name an expression uses (Wien's b,
# which no expression names, by its own). A value is the constant's only under one of its
# names: "V = 8.3 L" is a volume, never R, and "d = 3.0e8 m" a distance, never c (review).
_STATED_NAMES: Mapping[str, tuple[float, frozenset[str]]] = {
    "mu_0": (MU_0, frozenset({"μ0", "μ_0", "mu0", "mu_0"})),
    "epsilon_0": (EPSILON_0, frozenset({"ε0", "ε_0", "ϵ0", "ϵ_0", "epsilon0", "epsilon_0"})),
    "k_e": (COULOMB_K, frozenset({"k", "K", "k_e", "ke"})),
    "G_grav": (BIG_G, frozenset({"G"})),
    "h_planck": (PLANCK_H, frozenset({"h"})),
    "c_light": (SPEED_OF_LIGHT, frozenset({"c"})),
    "e_charge": (ELEMENTARY_CHARGE, frozenset({"e", "q_e", "qe"})),
    "m_e": (ELECTRON_MASS, frozenset({"m", "m_e", "me"})),
    "R_gas": (GAS_CONSTANT, frozenset({"R"})),
    "k_B": (BOLTZMANN, frozenset({"k", "k_B", "kB", "k_b"})),
    "hbar": (HBAR, frozenset({"ħ", "ℏ", "hbar", "h_bar"})),
    "R_inf": (RYDBERG, frozenset({"R", "R_H", "RH", "R_inf"})),
    "a_0": (BOHR_RADIUS, frozenset({"a_0", "a0"})),
    "sigma": (STEFAN_BOLTZMANN, frozenset({"σ", "sigma"})),  # noqa: RUF001 -- sigma is its own Greek name
    "b_wien": (WIEN_B, frozenset({"b"})),
}


def stated_constants(text: str) -> dict[str, float]:
    """Each constant ``text`` states its own value of: a value after one of the constant's
    names (``_STATED_NAMES``), within ``_STATED_REACH`` of it. "Find the de Broglie
    wavelength … m = 9.11e-31 kg, h = 6.63e-34" was worked with h = 6.6261e-34, and its
    7.27e-10 m missed the 7.28e-10 m the question's own h gives (kofi#103, STEM round,
    2026-12-06)."""
    found: dict[str, float] = {}
    for match in _STATED.finditer(text):
        name, value = match.group(1), float(match.group(2))
        for key, (constant, names) in _STATED_NAMES.items():
            if name in names and abs(value - constant) <= _STATED_REACH * constant:
                found[key] = value
    return found


@contextmanager
def taking_stated(constants: Mapping[str, float]) -> Iterator[None]:
    """A question's ``stated_constants`` taken for their constants inside the block, by every
    solver and expression (``constants.stated``)."""
    values = {
        _STATED_NAMES[name][0]: value for name, value in constants.items() if name in _STATED_NAMES
    }
    with stating(values):
        yield


def _notation() -> Notation:
    """Physics' notation with the question's own constants (``taking_stated``)."""
    constants = {
        name: (stated(value), symbol)
        for name, (value, symbol) in PHYSICS_NOTATION.constants.items()
    }
    if constants == PHYSICS_NOTATION.constants:
        return PHYSICS_NOTATION
    return replace(PHYSICS_NOTATION, constants=constants)


def evaluate(expression: str, values: Mapping[str, float]) -> float:
    """The number a physics expression gives. A domain error is a ValueError."""
    return _shared.evaluate(expression, values, _notation())


def to_latex(
    expression: str,
    symbols: Mapping[str, str],
    values: Mapping[str, float] | None = None,
) -> str:
    """A physics expression typeset: with the law's symbols, or with ``values`` plugged in.

    An angle (a name that starts with ``angle``) is in radians for the arithmetic and is
    shown in degrees, as the student wrote it.
    """
    angles = frozenset(name for name in values or () if name.startswith("angle"))
    return _shared.to_latex(expression, symbols, values, notation=_notation(), degrees=angles)
