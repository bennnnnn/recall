"""Planets, particles and water: what a question may name instead of giving numbers."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import TYPE_CHECKING

from app.modules.physics.ask import SENTENCE
from app.modules.physics.constants import (
    ELECTRON_MASS,
    ELEMENTARY_CHARGE,
    NEUTRON_MASS,
    PROTON_MASS,
)
from app.services.stem.unit_text import MASS_UNITS as MASS_UNIT_TABLE
from app.services.stem.unit_text import alternation
from app.services.text.text_match import word_index

if TYPE_CHECKING:
    from app.services.law_binding.spec import FormulaSpec

_BODY_WORDS = re.compile(
    r"\b(?:earth|moon|mars|jupiter|sun|venus|mercury|saturn|uranus|neptune|pluto)\b",
    re.IGNORECASE,
)
# The same question asked again somewhere else: "Would it be different on Mars?",
# "and also tell me how this changes on the Moon", "Compare with Jupiter."
_SIDE_MARK = re.compile(
    r"\b(?:different|differ\w*|chang\w*|compar\w*|versus|vs|instead|what\s+about|"
    r"how\s+about|also|same|as\s+well|would\s+(?:it|this|that|the\s+\w+))\b",
    re.IGNORECASE,
)


def side_questions(text: str) -> list[tuple[int, int]]:
    """Spans of the sentences that ask the question again on another body.

    Such a sentence names a body, marks a comparison, and states no value of its
    own. The main question stays on Earth: "How fast does it hit the ground?
    Would it be different on Mars?" is answered with Earth's g, and the model
    takes the comparison.
    """
    return [
        sentence.span()
        for sentence in SENTENCE.finditer(text)
        if _BODY_WORDS.search(sentence.group())
        and _SIDE_MARK.search(sentence.group())
        and not any(char.isdigit() for char in sentence.group())
    ]


def main_question(text: str) -> str:
    """The text without its side questions about another body."""
    spans = side_questions(text)
    if not spans:
        return text
    pieces: list[str] = []
    cursor = 0
    for start, end in spans:
        pieces.append(text[cursor:start])
        cursor = end
    pieces.append(text[cursor:])
    return " ".join(piece.strip() for piece in pieces if piece.strip())


# Mass (kg) and mean radius (m) of each body a school question names.
BODY_PROPERTIES: dict[str, tuple[float, float]] = {
    "earth": (5.9722e24, 6.371e6),
    "moon": (7.342e22, 1.7374e6),
    "mars": (6.4171e23, 3.3895e6),
    "jupiter": (1.8982e27, 6.9911e7),
    "sun": (1.9885e30, 6.957e8),
}


def body_name(mass: float, radius: float) -> str | None:
    """The body a mass and radius belong to, as a label: "Earth"."""
    for name, (body_mass, body_radius) in BODY_PROPERTIES.items():
        if math.isclose(mass, body_mass, rel_tol=1e-6) and math.isclose(
            radius, body_radius, rel_tol=1e-6
        ):
            return name.title()
    return None


# Bodies a question may name that the table has no numbers for.
_UNLISTED_BODIES = ("venus", "mercury", "saturn", "uranus", "neptune", "pluto")
_BODY = "|".join((*BODY_PROPERTIES, *_UNLISTED_BODIES))
_ANY_BODY = re.compile(rf"\b(?:{_BODY})\b")
# The body something orbits or stands on: "orbits Mars", "in orbit around the Moon".
_ORBITED = re.compile(
    rf"\b(?:orbits?|orbiting|around|orbit\s+of|in\s+orbit\s+(?:around|about)"
    rf"|(?:the\s+)?surface\s+of)\s+(?:the\s+)?({_BODY})\b"
)
# A body that does the orbiting: "The Earth orbits the Sun", "the Moon is in orbit".
# "The Moon, of mass 7.35e22 kg, orbits the Earth" has its own words between.
_ORBITER = re.compile(
    rf"\b({_BODY})(?:\s*,[^,.?!]{{0,60}},)?\s+(?:orbits|is\s+in\s+orbit|goes\s+(?:a)?round)\b"
)


def central_body(lower: str) -> tuple[float, float] | None:
    """(mass, radius) of the body a question's orbit or surface is about, or None.

    With more than one body named, only the one after "orbits", "around", "orbit of" or
    "the surface of" is it: "A probe from Earth orbits Mars" is about Mars, and the first
    body in the table was Earth. A body that does the orbiting ("The Earth orbits the
    Sun") is never it, and a body the table has no numbers for (Venus) gives none.
    """
    if names_another_moon(lower):
        # "Europa, a moon of Jupiter", "Ganymede, the largest moon": no table body's numbers.
        return None
    named = set(_ANY_BODY.findall(lower))
    orbited = set(_ORBITED.findall(lower))
    if len(orbited) == 1:
        (name,) = orbited
    elif not orbited and len(named) == 1 and not _ORBITER.search(lower):
        (name,) = named
    else:
        return None
    return BODY_PROPERTIES.get(name)


# What a central mass is the mass of: the planet, star or hole a body orbits or stands on.
CENTRAL_BODY_WORDS: tuple[str, ...] = (
    *BODY_PROPERTIES,
    "venus",
    "mercury",
    "saturn",
    "uranus",
    "neptune",
    "pluto",
    "planet",
    "star",
    "asteroid",
    "black hole",
    "neutron star",
    "white dwarf",
    "central",
    # "a body of mass 6e24 kg": what orbits is never called a body (ORBITING_BODY_WORDS).
    "body",
)
# What orbits a central body, or stands on it: its mass is never the central mass. A
# 500 kg satellite read as the mass Earth's orbit is about gave 6.9e-8 m/s for 7.55 km/s.
ORBITING_BODY_WORDS: tuple[str, ...] = (
    "satellite",
    "probe",
    "spacecraft",
    "spaceship",
    "space station",
    "station",
    "rocket",
    "shuttle",
    "capsule",
    "lander",
    "rover",
    "astronaut",
    "person",
    "man",
    "woman",
    "student",
    "ball",
    "rock",
    "stone",
    "box",
    "block",
    "apple",
)
_ORBITING = "|".join(re.escape(word) for word in ORBITING_BODY_WORDS)
# A mass in any unit the mass readers take (``unit_text.MASS_UNITS``, the gravitation
# extractor's own), and the tonne's short spellings: what is set aside as the orbiting body's
# must be read in every unit the central mass is, or "a 2000 lb satellite" became M (review,
# #2591).
_MASS_UNIT = rf"(?:{alternation(MASS_UNIT_TABLE)}|tons?|t)"
_MASS_VALUE = rf"(?<![\d.])\d[\d.]*(?:e[-+]?\d+)?\s*{_MASS_UNIT}\b"
# "a 500 kg satellite", "a satellite of mass 500 kg", "an astronaut weighing 70 kg".
_ORBITING_MASS = re.compile(
    rf"{_MASS_VALUE}\s+(?:[a-z-]+\s+)?(?:{_ORBITING})\b"
    rf"|\b(?:{_ORBITING})\s+(?:of|with|has|having|weighing|whose\s+mass\s+is)\s+"
    rf"(?:a\s+)?(?:mass\s+(?:of\s+)?)?(?:{_MASS_VALUE})",
    re.IGNORECASE,
)


_A_MASS = re.compile(rf"(?<![\d.])(\d+(?:\.\d+)?(?:e[-+]?\d+)?)\s*{_MASS_UNIT}\b")


def orbiting_body_masses(text: str) -> list[tuple[int, int]]:
    """Spans of the masses written onto a body that orbits or stands on another: "a 500 kg
    satellite", and a named body that orbits ("The Moon orbits the Earth. The Moon's mass
    is 7.35e22 kg")."""
    spans = [match.span() for match in _ORBITING_MASS.finditer(text)]
    for name in {match.group(1) for match in _ORBITER.finditer(text.lower())}:
        own = re.compile(
            rf"\b{name}(?:'s)?\s+(?:has\s+a\s+)?mass\s+(?:is\s+|of\s+|=\s*)?{_MASS_VALUE}"
            rf"|\bmass\s+of\s+(?:the\s+)?{name}\s+(?:is\s+|=\s*){_MASS_VALUE}"
            rf"|\b{name}\s*\(\s*{_MASS_VALUE}"
            rf"|\b{name},?\s+(?:of|with)\s+(?:a\s+)?mass\s+(?:of\s+)?{_MASS_VALUE}",
            re.IGNORECASE,
        )
        spans.extend(match.span() for match in own.finditer(text))
    return spans


def orbiting_mass_fills(params: dict[str, float], text: str) -> bool:
    """A stated mass written onto the orbiting body filled the central mass ``M``."""
    if "M" not in params:
        return False
    spans = orbiting_body_masses(text)
    return any(
        start <= match.start() < end
        and math.isclose(float(match.group(1)), params["M"], rel_tol=1e-9)
        for match in _A_MASS.finditer(text)
        for start, end in spans
    )


# The surface gravity (m/s²) a school question takes for a body it names.
# Jupiter and the Sun have no agreed school value (it turns on the radius
# quoted), so a solve that needs g there declines instead of using Earth's.
SCHOOL_GRAVITY: dict[str, float] = {"earth": 9.81, "moon": 1.62, "mars": 3.71}


# A planet or asteroid the question leaves unnamed: "on a planet", "another planet",
# "planet X". Its g is what the question works out or states; Earth's answered "on a planet,
# a ball dropped from 20 m takes 4 s" with -9.81 m/s² for 2.5 m/s².
_UNNAMED_BODY = re.compile(
    r"\b(?:an?|another|some)\s+(?:[a-z-]+\s+){0,2}?(?:planet|exoplanet|asteroid)s?\b"
    r"|\bplanet\s+[a-z]\b"
)
# A moon that is not ours: "a moon", "an icy moon", "moons", "Saturn's moon", "the moon of
# Jupiter", "Ganymede, the largest moon". Read as ours, Europa had the Moon's g. "The Moon",
# "Earth's moon" and a bare "moon" ("g moon = 1.62") are ours.
_ANOTHER_MOON = re.compile(
    r"\b(?:an?|another|one|some|its|their|which)\s+(?:[a-z-]+\s+){0,2}?moons?\b"
    r"|\bmoons\b"
    r"|\b(?!earth)[a-z]+['\u2019]s\s+(?:[a-z-]+\s+)?moons?\b"
    r"|\bmoons?\s+of\s+(?!(?:the\s+)?earth\b)"
    r"|\bthe\s+(?!moon\b)[a-z-]+\s+moons?\b"
)
_MOON = re.compile(r"\bmoon\b")
# Planets a school question names with no agreed g; Mercury only as a place, not the metal.
_NO_SCHOOL_G = re.compile(r"\b(?:venus|saturn|uranus|neptune|pluto)\b|\b(?:on|planet)\s+mercury\b")


def names_another_moon(lower: str) -> bool:
    """The question names a moon that is not ours: "a moon of Jupiter", "Saturn's moon"."""
    return _ANOTHER_MOON.search(lower) is not None


def names_our_moon(lower: str) -> bool:
    """The question names the Moon, Earth's, and no other."""
    return _MOON.search(lower) is not None and not names_another_moon(lower)


def names_body_without_school_gravity(lower: str) -> bool:
    """True when lowercased text names a body whose surface g has no school value, or a
    planet, moon or asteroid it does not name."""
    return (
        _UNNAMED_BODY.search(lower) is not None
        or names_another_moon(lower)
        or _NO_SCHOOL_G.search(lower) is not None
        or any(
            word_index(lower, name) != -1 for name in BODY_PROPERTIES if name not in SCHOOL_GRAVITY
        )
    )


def takes_school_g_elsewhere(spec: FormulaSpec, params: Mapping[str, float], lower: str) -> bool:
    """A filled law multiplies by a school g (Earth's, the Moon's, Mars's) that the question
    never stated, for a body whose g that is not: Europa took the Moon's, Phobos Mars's.

    A g the question gives the law ("a field strength of 3.7 N/kg") is its own, and so is
    the g a law is solved for ("a 1 m pendulum on a planet at 0.4 Hz: its g?").
    """
    from app.services.law_binding.inverse import solved_input

    unknown = solved_input(spec, params)
    if unknown is not None and unknown.name == "g":
        return False
    filled = params.get("g", SCHOOL_GRAVITY["earth"]) in SCHOOL_GRAVITY.values()
    return filled and (
        names_body_without_school_gravity(lower) or names_two_school_gravities(lower)
    )


_MARS = re.compile(r"\bmars\b")
# Earth as a place, not as the Moon's owner ("Earth's moon" is the Moon).
_EARTH = re.compile(r"\bearth\b(?!['\u2019]s\s+moon\b)")


def names_two_school_gravities(lower: str) -> bool:
    """The question names two bodies whose school g differ (Earth and the Moon), neither set
    aside: which one the weight, the fall or the swing is on is no one setting. "Weighs 50 N on
    Earth. What is its mass on the Moon?" took the Moon's g for the weight, 30.9 kg for
    5.10 kg (audit 2026-11-07)."""
    from app.modules.physics.set_aside import set_aside_owner

    named = {
        body
        for body, pattern in (("earth", _EARTH), ("moon", _MOON), ("mars", _MARS))
        for found in pattern.finditer(lower)
        if not set_aside_owner(lower, found.start())
    }
    if "moon" in named and not names_our_moon(lower):
        named.discard("moon")
    return len(named) > 1


# Charge magnitude (C) of each particle a question names; e is exact in SI.
PARTICLE_CHARGES: dict[str, float] = {
    "electron": ELEMENTARY_CHARGE,
    "proton": ELEMENTARY_CHARGE,
    "alpha particle": 2 * ELEMENTARY_CHARGE,
}


def named_particle_charge(lower: str) -> float | None:
    """The charge magnitude of the one particle named in lowercased text."""
    named = [charge for name, charge in PARTICLE_CHARGES.items() if word_index(lower, name) != -1]
    return named[0] if len(named) == 1 else None


# Rest mass (kg) of each particle a question names. Pint has no alpha-particle mass, so it is
# the CODATA 2022 value Pint's other masses come from.
PARTICLE_MASSES: dict[str, float] = {
    "electron": ELECTRON_MASS,
    "proton": PROTON_MASS,
    "neutron": NEUTRON_MASS,
    "alpha particle": 6.6446573450e-27,
}


def named_particle_mass(lower: str) -> float | None:
    """The rest mass of the one particle named in lowercased text."""
    named = [mass for name, mass in PARTICLE_MASSES.items() if word_index(lower, name) != -1]
    return named[0] if len(named) == 1 else None


# Water, as a school question means it when it gives no number for it.
WATER_SPECIFIC_HEAT = 4186.0  # J/(kg·K)
WATER_DENSITY = 1000.0  # kg/m³
SEA_LEVEL_PRESSURE = 101325.0  # Pa
# Another substance in the question: water's numbers may not be the ones meant.
_OTHER_MEDIA = (
    "sea",
    "seawater",
    "saltwater",
    "brine",
    "salt",
    "steam",
    "oil",
    "mercury",
    "alcohol",
    "ethanol",
    "glycerin",
)
_SOLIDS = (
    "ice",
    "copper",
    "iron",
    "aluminium",
    "aluminum",
    "steel",
    "lead",
    "brass",
    "glass",
    "metal",
)


# An amount of something names it, listed or not: "50 g of ethanol", "200 mL of milk".
_AMOUNT_OF = re.compile(
    r"\d\s*(?:mg|g|kg|grams?|kilograms?|ml|millilit(?:re|er)s?|l|lit(?:re|er)s?|cm\^?3|cm³"
    r"|m\^?3|m³)\s+of\s+(?:(?:a|an|the|some|hot|cold|warm|cool|boiling|pure|fresh|tap"
    r"|distilled|liquid)\s+)*([a-z]+)"
)


def names_only_water(lower: str, *, separate_solid: bool = False) -> bool:
    """A unique water reference. Only a separately identified solid with its
    own mass and volume can be excluded when checking for competing media."""
    excluded = _OTHER_MEDIA if separate_solid else _OTHER_MEDIA + _SOLIDS
    return (
        word_index(lower, "water") != -1
        and all(word_index(lower, other) == -1 for other in excluded)
        and all(
            noun == "water" or (separate_solid and noun in _SOLIDS)
            for noun in _AMOUNT_OF.findall(lower)
        )
    )
