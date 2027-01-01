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
from app.modules.physics.extractors.stated_constant import (
    follows_number,
    named_value,
    symbol_value,
    value_first,
)
from app.modules.physics.stated_units import is_its_own_kind, own_unit_length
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
_STATED = symbol_value(r"(?<!\.)([^\W\d]\w{0,8})\b")
# How near the constant a stated value must be to be its value: a rounding of it (6.63e-34
# for 6.62607e-34 is 0.06% off, 3e8 for c 0.07%), never another quantity.
_STATED_REACH = 0.01
# The names each constant goes by in a question, by the name an expression uses (Wien's b,
# which no expression names, by its own). A value is the constant's only under one of its
# names: "V = 8.3 L" is a volume, never R, and "d = 3.0e8 m" a distance, never c (review).
# A unit after the value must be the constant's own kind ("R = 8.3 Ω" is a resistance;
# ``stated_units``).
_STATED_NAMES: Mapping[str, tuple[float, frozenset[str], str]] = {
    "mu_0": (MU_0, frozenset({"μ0", "μ_0", "mu0", "mu_0"}), "N/A**2"),
    "epsilon_0": (
        EPSILON_0,
        frozenset({"ε0", "ε_0", "ϵ0", "ϵ_0", "epsilon0", "epsilon_0"}),
        "F/m",
    ),
    "k_e": (COULOMB_K, frozenset({"k", "K", "k_e", "ke"}), "N*m**2/C**2"),
    "G_grav": (BIG_G, frozenset({"G"}), "N*m**2/kg**2"),
    "h_planck": (PLANCK_H, frozenset({"h"}), "J*s"),
    "c_light": (SPEED_OF_LIGHT, frozenset({"c"}), "m/s"),
    "e_charge": (ELEMENTARY_CHARGE, frozenset({"e", "q_e", "qe"}), "C"),
    "m_e": (ELECTRON_MASS, frozenset({"m", "m_e", "me"}), "kg"),
    "R_gas": (GAS_CONSTANT, frozenset({"R"}), "J/(mol*K)"),
    "k_B": (BOLTZMANN, frozenset({"k", "k_B", "kB", "k_b"}), "J/K"),
    "hbar": (HBAR, frozenset({"ħ", "ℏ", "hbar", "h_bar"}), "J*s"),
    "R_inf": (RYDBERG, frozenset({"R", "R_H", "RH", "R_inf"}), "1/m"),
    "a_0": (BOHR_RADIUS, frozenset({"a_0", "a0"}), "m"),
    "sigma": (STEFAN_BOLTZMANN, frozenset({"σ", "sigma"}), "W/(m**2*K**4)"),  # noqa: RUF001 -- sigma is its own Greek name
    "b_wien": (WIEN_B, frozenset({"b"}), "m*K"),
}
# The words each constant goes by, a value after them its own: "the speed of light is 3e8",
# "Planck's constant = 6.63e-34", "take the gas constant as 8.3" (``stated_constant``).
_STATED_WORDS: Mapping[str, str] = {
    "c_light": r"speed\s+of\s+light",
    "h_planck": r"planck(?:['\u2019]s)?\s+constant",
    "G_grav": r"(?:universal\s+)?gravitational\s+constant",
    "R_gas": r"(?:universal\s+|molar\s+|ideal\s+)?gas\s+constant",
    "e_charge": r"elementary\s+charge|charge\s+(?:of|on)\s+(?:an?\s+|the\s+)?electron"
    r"|electron(?:['\u2019]s)?\s+charge",
    "m_e": r"mass\s+of\s+(?:an?\s+|the\s+)?electron|electron(?:['\u2019]s)?\s+mass",
    "k_B": r"boltzmann(?:['\u2019]s)?\s+constant",
    "k_e": r"coulomb(?:['\u2019]s)?\s+constant",
    "epsilon_0": r"permittivity\s+of\s+(?:free\s+space|(?:a\s+|the\s+)?vacuum)",
    "mu_0": r"permeability\s+of\s+(?:free\s+space|(?:a\s+|the\s+)?vacuum)",
    "sigma": r"stefan[-\s]boltzmann\s+constant",
}


def stated_constants(text: str) -> dict[str, float]:
    """Each constant ``text`` states its own value of: a value after one of the constant's
    names (``_STATED_NAMES``), within ``_STATED_REACH`` of it. "Find the de Broglie
    wavelength … m = 9.11e-31 kg, h = 6.63e-34" was worked with h = 6.6261e-34, and its
    7.27e-10 m missed the 7.28e-10 m the question's own h gives (kofi#103, STEM round,
    2026-12-06)."""
    found: dict[str, float] = {}
    for key, value, _span, by_symbol in _statements(text):
        if by_symbol:
            found[key] = value
        else:
            found.setdefault(key, value)
    return found


def stated_constant_spans(text: str, keys: frozenset[str]) -> list[tuple[int, int]]:
    """Where ``text`` states its own value of one of the constants ``keys`` names, by its
    own symbol or words: never a bare "m", which is a body's mass as often as an electron's
    (``binding_values.particle_setting_spans``)."""
    return [
        span
        for key, _value, span, by_symbol in _statements(text)
        if key in keys and not (by_symbol and text[span[0]] in "mkK" and text[span[0] + 1] in " =≈")
    ]


# A verb that sets a constant's value, right before its statement: "Use μ0 = …", "taking h as".
_SETTING_LEAD = re.compile(
    r"\b(?:take|taking|use|using|assume|assuming)\s+(?:that\s+)?(?:the\s+)?"
    r"(?:values?\s+(?:of\s+)?)?$",
    re.IGNORECASE,
)
# What a set-aside statement leaves: "()", a comma or a full stop with nothing before it, and
# a comma before the sentence's end ("…inside? .", "(  )", "…500 nm? , .").
_EMPTY_CLAUSE = re.compile(
    r"\(\s*\)|(?<=[.?!,;(])\s*[.,;]+|^\s*[,;]+|\s*,\s*(?=[.?!)]|$)"
    r"|\s*\band\b\s*(?=[,.;?!)]|$)|(?<=\()\s*\band\b\s*|\s+(?=[,.;?!)](?!\d))"
)
# A particle's own charge and mass are values the question gives that particle ("e = 1.6e-19
# C" is the electron's charge): the binder reads them (``binding_values``), never set aside.
_PARTICLE_SETTINGS = frozenset({"e_charge", "m_e"})


def law_constant_spans(text: str) -> list[tuple[int, int]]:
    """Where ``text`` states a law's own constant, its value and its unit ("μ0 = 4π x 10^-7 T
    m/A", "h = 6.63e-34 J s"): a setting the solve takes (``stated_constants``), never one of
    the question's quantities. "Magnetic field 5 cm from a long straight wire carrying 10 A? μ0
    = 4πx10^-7 T m/A" read 10^-7 T as a stated field and the wire's law declined, so the model
    answered 20 μT for 40 μT (physics round, 2026-12-18); h's 6.63e-34 J beside a photon's
    wavelength was a second energy the law left unused."""
    spans: list[tuple[int, int]] = []
    for key, _value, (start, end), _by_symbol in _statements(text):
        # ``_statements`` yields only a constant written in its own unit, so it measures.
        unit = own_unit_length(text[end:], _STATED_NAMES[key][2]) or 0
        if key not in _PARTICLE_SETTINGS:
            # The verb that sets it goes with it: "Use μ0 = …" leaves no "Use" asking nothing.
            lead = _SETTING_LEAD.search(text, 0, start)
            spans.append((start if lead is None else lead.start(), end + unit))
    return spans


def without_law_constants(text: str) -> str:
    """``text`` with each statement of a law's own constant set aside (``law_constant_spans``):
    the extractors read the question's quantities only."""
    spans = law_constant_spans(text)
    if not spans:
        return text
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        # A statement read by its words and by its symbol is one span, cut once: cut twice,
        # "The speed of light in vacuum c = 3e8 m/s. A photon …" lost its own words (review).
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    for start, end in reversed(merged):
        text = text[:start] + text[end:]
    # Until nothing is left to tidy: "(h = …, c = …)" leaves ", " inside its brackets.
    tidied = _EMPTY_CLAUSE.sub("", text)
    while tidied != text:
        text, tidied = tidied, _EMPTY_CLAUSE.sub("", tidied)
    return text.strip()


def _statements(text: str) -> Iterator[tuple[str, float, tuple[int, int], bool]]:
    """Each statement of a constant's own value: its key, the value, where it is written, and
    whether by its symbol (``_STATED``) or its words (``_STATED_WORDS``)."""
    for match in _STATED.finditer(text):
        name, value = match.group(1), float(match.group(2))
        if len(name) == 1 and follows_number(text, match.start()):
            continue
        for key, (constant, names, unit) in _STATED_NAMES.items():
            near = name in names and abs(value - constant) <= _STATED_REACH * constant
            if near and is_its_own_kind(text[match.end() :], unit):
                yield key, value, match.span(), True
    # By its name in words too, the same reach and kind held (``_STATED_WORDS``).
    for key, words in _STATED_WORDS.items():
        constant, _names, unit = _STATED_NAMES[key]
        for match in (
            *named_value(words).finditer(text),
            *value_first(rf"(?:{words})\b").finditer(text),
        ):
            value = abs(float(match.group(1)))
            near = abs(value - constant) <= _STATED_REACH * constant
            if near and is_its_own_kind(text[match.end() :], unit):
                yield key, value, match.span(), False


def stated_constant_values(text: str) -> list[tuple[float, float, str]]:
    """Each constant ``text`` states its own value of, as (its own value, the stated one, its
    unit): what a filled law is held to (``stated_defaults.fills_a_default``)."""
    return [
        (_STATED_NAMES[key][0], value, _STATED_NAMES[key][2])
        for key, value in stated_constants(text).items()
    ]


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
