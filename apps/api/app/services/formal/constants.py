"""The standard constants a school question may rely on without stating them.

A constant the model adds must be one of these, within ``TOLERANCE`` of its value in the same
kind of unit: g as 9.8 or 9.81 m/s², c, the speed of sound in air, water's density and
specific heat, and so on; or air's (or a vacuum's) refractive index, 1, quoted by its
medium's name in a refraction question (``is_named_standard``). Anything else a question does
not state is a number the model made up, and the setup is refused.
"""

from __future__ import annotations

import re
from typing import Any

TOLERANCE = 0.03

# (value, unit) in units pint reads.
CONSTANTS: tuple[tuple[float, str], ...] = (
    (9.81, "m/s**2"),  # g; 9.8 and 10 are within or noted below
    (10.0, "m/s**2"),  # g as many school books round it
    (6.674e-11, "N*m**2/kg**2"),  # G
    (2.998e8, "m/s"),  # c
    (343.0, "m/s"),  # sound in air (340 within tolerance)
    (1.602e-19, "C"),  # e
    (9.109e-31, "kg"),  # electron mass
    (1.673e-27, "kg"),  # proton mass
    (6.626e-34, "J*s"),  # h
    (8.988e9, "N*m**2/C**2"),  # Coulomb's k
    (8.854e-12, "F/m"),  # epsilon_0
    (1.257e-6, "H/m"),  # mu_0
    (6.022e23, "1/mol"),  # Avogadro
    (8.314, "J/(mol*K)"),  # R
    (0.08206, "L*atm/(mol*K)"),  # R in L atm
    (1.381e-23, "J/K"),  # Boltzmann
    (5.670e-8, "W/(m**2*K**4)"),  # Stefan-Boltzmann
    (101325.0, "Pa"),  # one atmosphere
    (1000.0, "kg/m**3"),  # water's density
    (1.225, "kg/m**3"),  # air's density
    (4186.0, "J/(kg*K)"),  # water's specific heat (4180, 4184, 4200 within)
    (3.34e5, "J/kg"),  # water's latent heat of fusion
    (2.26e6, "J/kg"),  # water's latent heat of vaporisation
    (5.972e24, "kg"),  # Earth's mass
    (6.371e6, "m"),  # Earth's radius
    (1.989e30, "kg"),  # the Sun's mass
    (7.35e22, "kg"),  # the Moon's mass
    (1.737e6, "m"),  # the Moon's radius
    (1.496e11, "m"),  # one astronomical unit
)


# A constant a question relies on only where it names the medium it belongs to: air's (or a
# vacuum's) refractive index, 1, in a refraction question ("from water (n=1.33) into air" left
# the setup refused, and a reply's "sin θ₂ = 0.855 has no solution" stood, live physics round,
# 2026-12-18). The given quotes that medium from the question; a bare dimensionless 1 anywhere
# else is a ratio the model made up ("a light string … ignore air resistance" is no
# refraction, review of #3128).
_MEDIUM = re.compile(r"\b(?:air|vacuum)\b", re.IGNORECASE)
# A refraction question by its own words: "to the normal" alone is a mechanics word too ("the
# normal force", review of #3128).
_REFRACTION = re.compile(r"\b(?:refract\w*|snell\w*)\b", re.IGNORECASE)
_INDEX_OF_A_MEDIUM = 1.0


def is_named_standard(magnitude: float, units: Any, quote: str, question: str) -> bool:
    """``magnitude`` is air's or a vacuum's refractive index, quoted by its medium's name
    from a refraction question."""
    return (
        bool(units.dimensionless)
        and abs(magnitude - _INDEX_OF_A_MEDIUM) <= TOLERANCE * _INDEX_OF_A_MEDIUM
        and _MEDIUM.search(quote) is not None
        and quote.strip().casefold() in question.casefold()
        and _REFRACTION.search(question) is not None
    )


def is_standard(magnitude: float, units: Any, registry: Any) -> bool:
    """``magnitude`` in ``units`` (both in base SI) is one of the standard constants."""
    for value, unit in CONSTANTS:
        known = registry.Quantity(value, unit).to_base_units()
        if known.dimensionality != units.dimensionality:
            continue
        if magnitude and abs(magnitude - known.magnitude) <= TOLERANCE * abs(known.magnitude):
            return True
    return False


def standard_value(units: Any, registry: Any) -> float | None:
    """The value, in base SI, of the one standard constant of ``units``' kind, for a constant
    the setup named with no value (water's specific heat in a mixing question); None when no
    constant or more than one is of that kind (a speed: light's or sound's)."""
    found = [
        known.magnitude
        for value, unit in CONSTANTS
        if (known := registry.Quantity(value, unit).to_base_units()).dimensionality
        == units.dimensionality
    ]
    if not found or any(abs(v - found[0]) > TOLERANCE * abs(found[0]) for v in found):
        return None
    return float(found[0])
