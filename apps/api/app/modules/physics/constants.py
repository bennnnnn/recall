# ruff: noqa: RUF003 -- each constant's comment writes its textbook symbol (σ, μ₀).
"""The physical constants physics solves and prints with, each read once from Pint.

One home for every solver, extractor and the expression notation, so no file types a
constant again. A test pins each CODATA magnitude, so a Pint upgrade cannot move an answer.
Values are in SI base units.

A question may state its own value of one ("h = 6.63e-34", "G = 6.67e-11"): a solve
works with that value, as the student does (``stated``; ``expression.stated_constants`` reads
them, ``solver.solve_physics`` sets them for its solve).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar

from app.services.units import constant

SPEED_OF_LIGHT = constant("speed_of_light")  # c, m/s
ELEMENTARY_CHARGE = constant("elementary_charge")  # e, C
ELECTRON_MASS = constant("electron_mass")  # mₑ, kg
PROTON_MASS = constant("proton_mass")  # kg
NEUTRON_MASS = constant("neutron_mass")  # kg
PLANCK_H = constant("planck_constant")  # h, J·s
HBAR = constant("hbar")  # ħ, J·s
BIG_G = constant("gravitational_constant")  # G, N·m²/kg²
GAS_CONSTANT = constant("molar_gas_constant")  # R, J/(mol·K)
BOLTZMANN = constant("boltzmann_constant")  # k_B, J/K
STEFAN_BOLTZMANN = constant("stefan_boltzmann_constant")  # σ, W/(m²·K⁴)
WIEN_B = constant("wien_wavelength_displacement_law_constant")  # b, m·K
RYDBERG = constant("rydberg_constant")  # R∞, 1/m
BOHR_RADIUS = constant("bohr_radius")  # a₀, m
EPSILON_0 = constant("vacuum_permittivity")  # ε₀, F/m
MU_0 = constant("vacuum_permeability")  # μ₀, H/m
COULOMB_K = 1.0 / (4.0 * math.pi * EPSILON_0)  # k_e, N·m²/C²

# The question's own values of the constants above, by the constant's value, while one
# question is solved.
_STATED: ContextVar[Mapping[float, float] | None] = ContextVar("stated_constants", default=None)


# A constant the table defines by another, by the other's value: Coulomb's k is 1/(4πε₀)
# and ħ is h/2π. A question stating one states the other: "ε₀ = 8.9 × 10^-12 F/m" beside
# Coulomb's law (which reads k) was solved with the table's k (review of #3133).
_PARTNERS: Mapping[float, tuple[float, Callable[[float], float]]] = {
    COULOMB_K: (EPSILON_0, lambda epsilon: 1.0 / (4.0 * math.pi * epsilon)),
    EPSILON_0: (COULOMB_K, lambda k: 1.0 / (4.0 * math.pi * k)),
    HBAR: (PLANCK_H, lambda h: h / (2.0 * math.pi)),
    PLANCK_H: (HBAR, lambda hbar: hbar * 2.0 * math.pi),
}


def stated(value: float) -> float:
    """A constant as the question being solved states it, or as it states the constant's
    partner (``_PARTNERS``), else its own value."""
    values = _STATED.get()
    if values is None:
        return value
    if value in values:
        return values[value]
    partner = _PARTNERS.get(value)
    if partner is not None and partner[0] in values:
        return partner[1](values[partner[0]])
    return value


@contextmanager
def stating(values: Mapping[float, float]) -> Iterator[None]:
    """Each constant (by its value) taken as the question's own value inside the block."""
    token = _STATED.set(values)
    try:
        yield
    finally:
        _STATED.reset(token)
