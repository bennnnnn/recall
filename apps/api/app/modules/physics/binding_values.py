"""The values a physics binding fills without reading them from the question.

A setting an input takes when the question names it without a number (g,
a planet's mass, an electron's charge, water's c), in the unit physics writes it.
"""

from __future__ import annotations

import re

from app.modules.physics.ask import ask_clause
from app.modules.physics.bodies import (
    central_body,
    named_particle_charge,
    named_particle_mass,
    names_only_water,
)
from app.modules.physics.display import si_symbol
from app.modules.physics.extractors.stated_constant import (
    ATMOSPHERE,
    WATER_DENSITY,
    WATER_HEAT,
    value_or_default,
)
from app.modules.physics.extractors.surface_gravity import detect_gravity
from app.services.law_binding.spec import VariableSpec
from app.services.text.text_match import word_index


def fallback_value(variable: VariableSpec, text: str, lower: str) -> float | None:
    """A setting an unstated input takes: g, a named planet's mass, an electron's charge.
    Its value as the question states it, when it does ("density of water 998", "e = 1.6e-19":
    ``stated_constant``, ``expression.stated_constants``); None when it states one unread."""
    fallback = variable.fallback
    if fallback == "gravity":
        return detect_gravity(text)
    if fallback in {"body_mass", "body_radius"}:
        body = central_body(lower)
        return None if body is None else body[0 if fallback == "body_mass" else 1]
    if fallback in {"particle_charge", "particle_mass"}:
        return _particle_value(fallback, text, lower)
    if fallback == "calorimeter_water":
        # The water a hot object is dropped into: its c, whatever else the question names.
        return value_or_default(text, WATER_HEAT) if word_index(lower, "water") != -1 else None
    if fallback in {"water_specific_heat", "water_density"}:
        if not names_only_water(lower):
            return None
        return value_or_default(
            text, WATER_HEAT if fallback == "water_specific_heat" else WATER_DENSITY
        )
    if fallback == "sea_level_pressure":
        return value_or_default(text, ATMOSPHERE)
    if fallback == "incident_from_air":
        return AIR_INDEX if light_enters_from_air(lower) else None
    if fallback == "leaves_into_air":
        return AIR_INDEX if light_leaves_into_air(lower) else None
    return None


def particle_setting_spans(text: str) -> list[tuple[int, int]]:
    """Where a question that names a particle states its own e or mₑ: a setting the particle's
    charge or mass is worked from (``_particle_value``), never the charge or mass itself. "An
    alpha particle … Take the elementary charge as 1.6e-19 C" bound 1.6e-19 C as its charge,
    1.6e-17 J for 3.2e-17 J (review of #3118)."""
    from app.modules.physics.expression import stated_constant_spans

    lower = text.lower()
    if named_particle_charge(lower) is None and named_particle_mass(lower) is None:
        return []
    return stated_constant_spans(text, frozenset({"e_charge", "m_e"}))


def _particle_value(fallback: str, text: str, lower: str) -> float | None:
    """The named particle's charge or mass, in the question's own e or mₑ when it states one
    ("e = 1.6e-19 C": the student's charge, never CODATA's)."""
    from app.modules.physics.constants import ELECTRON_MASS, ELEMENTARY_CHARGE
    from app.modules.physics.expression import stated_constants

    stated = stated_constants(text)
    if fallback == "particle_charge":
        charge = named_particle_charge(lower)
        own = stated.get("e_charge")
        return charge if charge is None or own is None else charge * own / ELEMENTARY_CHARGE
    mass = named_particle_mass(lower)
    own = stated.get("m_e")
    return own if mass == ELECTRON_MASS and own is not None else mass


AIR_INDEX = 1.0
# Light that strikes, hits or enters a medium. Read alone, it came from air.
_ENTERS_RE = re.compile(
    r"\b(?:strikes?|striking|hits?|hitting|incident\s+on|falls?\s+on|falling\s+on"
    r"|enters?|entering)\b"
)
# Light said to leave a medium: "leaves the glass", "emerges into air".
_LEAVES = (
    r"leaves?|leaving|emerges?|emerging|exits?|exiting|escapes?|escaping|out\s+of"
    r"|into\s+(?:the\s+)?(?:air|vacuum)"
)
_LEAVES_RE = re.compile(rf"\b(?:{_LEAVES})\b")
# Light inside a medium: "inside the glass", "travelling in water". Light "travelling in
# air" starts in air.
_INSIDE = (
    rf"inside|within|internal(?:ly)?|{_LEAVES}"
    r"|(?:travel\w*|mov(?:es|ing))\s+in(?!\s+(?:(?:the|a)\s+)?(?:air|vacuum)\b)"
    r"|underwater|under\s+water|submerged|beneath|below\s+the\s+surface"
)
_NOT_A_MEDIUM = (
    r"(?:(?:a|an|the)\s+)?(?:air|surface|boundary|interface|normal|vacuum|horizontal|vertical)\b"
)
# Light that starts inside a medium, or comes from a named one, is not from air.
_STARTS_INSIDE_RE = re.compile(
    rf"\b(?:{_INSIDE}|from\s+(?!{_NOT_A_MEDIUM})(?:a\s+|an\s+|the\s+)?[a-z]+)\b"
)
# Said to start inside, as a decline reads it: "from" only as a passage from one medium to
# the next ("from glass into air"). "Light from a lamp in air" starts in air.
_PASSES_FROM_INSIDE_RE = re.compile(
    rf"\b(?:{_INSIDE}|from\s+(?!{_NOT_A_MEDIUM})(?:a\s+|an\s+|the\s+)?[a-z]+"
    r"\s+(?:in)?to\b)\b"
)


def light_enters_from_air(lower: str) -> bool:
    """A ray that strikes a medium and is never said to start inside one."""
    # The incident medium has to be the source. "Refraction in air"
    # describes the destination and cannot imply the incident index.
    if word_index(lower, "from air") >= 0 or word_index(lower, "from a vacuum") >= 0:
        return True
    return _ENTERS_RE.search(lower) is not None and _STARTS_INSIDE_RE.search(lower) is None


# Light that passes from a named medium straight into air or a vacuum, in one sentence ("from
# water (n=1.33) into air", "from glass of refractive index 1.5 into the air"). A decimal point
# stays inside the sentence; no other medium comes between ("from glass into water and then
# into air" enters water first, review of #3128).
_PASSES_ON = r"\b(?:into|enters?|entering|through|passes|passing|then)\b"
_FROM_A_MEDIUM_INTO_AIR_RE = re.compile(
    rf"\bfrom\s+(?!{_NOT_A_MEDIUM})(?:a\s+|an\s+|the\s+)?[a-z]+"
    rf"(?:(?!{_PASSES_ON})(?:[^.;?!]|\.(?=\d))){{0,80}}?"
    r"\binto\s+(?:the\s+)?(?:air|a\s+vacuum|vacuum)\b"
)
# Something sent back into air ("part of it reflects back into the air"), or air's own index
# written beside it ("into air (n = 1)"): the light's way into air is not the asked one, or
# its index is stated and read as written.
_NOT_THE_WAY_OUT_RE = re.compile(
    r"\breflect\w*|\b(?:air|vacuum)\s*[,(]?\s*(?:n\b|n\s*=|index|refractive)"
    r"|\bindex\s+of\s+(?:the\s+)?(?:air|vacuum)\b"
)


def light_leaves_into_air(lower: str) -> bool:
    """Light goes from a named medium into air: the medium it enters is air, as a ray that
    strikes a medium came from air (``light_enters_from_air``). Never light said to start in
    air, a reflection back into it, or air's index the question writes itself (review of
    #3128: "a laser in air strikes glass; part reflects back into the air" took n₂ = 1)."""
    return (
        _FROM_A_MEDIUM_INTO_AIR_RE.search(lower) is not None
        and _NOT_THE_WAY_OUT_RE.search(lower) is None
    )


def light_starts_inside(text: str) -> bool:
    """The light is said to start inside a medium: it travels in water, it leaves glass.

    Where the ask puts what it asks ("its wavelength inside the glass") is not where the
    light starts; light the ask says leaves a medium ("as it emerges into air") does.
    """
    lower = text.lower()
    clause = ask_clause(text)
    asked_at = -1 if clause is None else lower.rfind(clause.lower())
    asked_at = len(lower) if asked_at < 0 else asked_at
    return (
        _PASSES_FROM_INSIDE_RE.search(lower, 0, asked_at) is not None
        or _LEAVES_RE.search(lower, asked_at) is not None
    )


def si_unit(variable: VariableSpec) -> str:
    if variable.name.startswith("angle"):
        return "deg"
    return si_symbol(variable.dimension) if variable.dimension else ""
