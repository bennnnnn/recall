"""Magnetism: force on a current or a moving charge, flux, solenoids and motional emf."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.modules.physics.bodies import named_particle_mass
from app.modules.physics.constants import ELEMENTARY_CHARGE
from app.modules.physics.extractors.angles import _stated_angle
from app.modules.physics.extractors.assignments import strip_param_assignments
from app.modules.physics.extractors.circuit_patterns import (
    _COULOMB_PATTERN,
)
from app.modules.physics.extractors.cues import (
    _has_cue_either_case,
)
from app.modules.physics.extractors.fluid_readings import AREA_PATTERN
from app.modules.physics.extractors.school_extensions import blocks_field
from app.modules.physics.extractors.stated_values import find_value_with_specific_unit
from app.modules.physics.extractors.unit_patterns import (
    AMP_PATTERN,
    DECIMAL,
    DEGREE_WORD,
    LENGTH_UNIT_PATTERN,
    MASS_UNITS,
    NUMBER,
    TESLA_PATTERN,
    VELOCITY_UNIT_PATTERN,
    with_prefixes,
)
from app.modules.physics.page_sense import describes_carrier
from app.modules.physics.schemas import PhysicsIntent
from app.services.text.text_match import has_equation

_MAGNETISM_CUES = (
    "magnetic field",
    "magnetic flux",
    "solenoid",
    "flux density",
    "motional emf",
    "magnetic radius",
    "charged particle radius",
)

# A cue reads no value, so it may read the table's prefixed teslas too: "a 50 µT field"
# went unread (audit 2026-11-07). The field itself is read in its base unit.
_TESLA = with_prefixes(TESLA_PATTERN)

_MAGNETISM_CUE_RES: tuple[re.Pattern[str], ...] = (
    # A tesla value beside a current or a charge is the signature itself.
    re.compile(
        rf"\d\s*(?:{_TESLA})(?![A-Za-z0-9]).{{0,80}}?"
        rf"\d\s*(?:A|amps?|amperes?|C|coulombs?)(?![A-Za-z0-9])"
    ),
    re.compile(
        rf"\d\s*(?:A|amps?|amperes?|C|coulombs?)(?![A-Za-z0-9]).{{0,80}}?"
        rf"\d\s*(?:{_TESLA})(?![A-Za-z0-9])"
    ),
    # A named particle in a field: "a proton at 3e6 m/s in a 0.5 T field".
    re.compile(
        rf"\b(?:[Pp]roton|[Ee]lectron|[Aa]lpha particle)\b.{{0,80}}?"
        rf"\d\s*(?:{_TESLA})(?![A-Za-z0-9])"
    ),
)


_Value = tuple[float, str]


@dataclass(frozen=True)
class _MagnetismGivens:
    """The values a magnetism question states, each read once by its unit and keywords."""

    field: _Value | None
    current: _Value | None
    charge: _Value | None
    speed: _Value | None
    mass: _Value | None
    length: _Value | None
    area: _Value | None
    radius: _Value | None


def _magnetism_givens(cleaned: str, lower: str) -> _MagnetismGivens:
    """The stated values; a named proton or electron states its charge and mass."""
    field = find_value_with_specific_unit(cleaned, TESLA_PATTERN)
    current = find_value_with_specific_unit(cleaned, AMP_PATTERN)
    charge = find_value_with_specific_unit(cleaned, _COULOMB_PATTERN)
    speed = find_value_with_specific_unit(cleaned, VELOCITY_UNIT_PATTERN)
    mass = find_value_with_specific_unit(cleaned, MASS_UNITS, ("mass", "particle"))
    length = find_value_with_specific_unit(
        cleaned, LENGTH_UNIT_PATTERN, ("wire", "conductor", "long", "length")
    )
    area = find_value_with_specific_unit(cleaned, AREA_PATTERN)
    radius = find_value_with_specific_unit(
        cleaned, LENGTH_UNIT_PATTERN, ("distance", "from", "radius", "away"), require_keyword=True
    )

    if charge is None and re.search(r"\b(?:proton|electron)\b", cleaned, re.IGNORECASE):
        # Magnetic force here is a magnitude; the sign distinguishes the
        # direction, which this scalar template intentionally does not infer.
        charge = (ELEMENTARY_CHARGE, "C")
    if mass is None and (particle := named_particle_mass(lower)) is not None:
        # "a proton travels at 3e6 m/s": the particle names its mass.
        mass = (particle, "kg")
    return _MagnetismGivens(field, current, charge, speed, mass, length, area, radius)


# A labelled measured charge is a given, just as an unlabelled one is.
# Anchor the full quantity so algebra, an expression on the right and a
# second assigned charge cannot enter the single-carrier force reader.
_CHARGE_LABEL = re.compile(
    rf"(?<![\w+*/^=\u00d7\u00b7\u22c5-])(?<![\dxX+*/^=\u00d7\u00b7\u22c5-]\s)[eqQ]\s*=\s*(?={NUMBER}\s*(?:{_COULOMB_PATTERN})\b(?!\s*[+*/^=-]))"
)


# "e = 1.6e-19 C" is the charge of a proton or an electron, never of an alpha particle or
# a charge of 3e.
_ONE_E = re.compile(r"\b(?:proton|electron|positron)s?\b", re.IGNORECASE)
_MORE_E = re.compile(r"\balpha\b|\bions?\b|\bnucle(?:us|i)\b|\d\s*e\b", re.IGNORECASE)


def _without_charge_label(cleaned: str) -> str:
    label = _CHARGE_LABEL.search(cleaned)
    if label is None:
        return cleaned
    rest = cleaned[: label.start()] + cleaned[label.end() :]
    if label[0].startswith("e") and (not _ONE_E.search(rest) or _MORE_E.search(rest)):
        return cleaned
    return rest


def _extract_magnetism_intent(cleaned: str) -> PhysicsIntent | None:
    # The tesla signature is case-sensitive (a bare lowercase t is a tonne), so
    # this gate reads the original casing the way the pre-filter now does.
    if not _has_cue_either_case(cleaned, _MAGNETISM_CUES, _MAGNETISM_CUE_RES):
        return None
    # Hall voltage uses the same current, field, and thickness as F = BIL.
    # The catalog law owns it; this extractor must not answer first.
    if re.search(r"\bhall\b", cleaned, re.IGNORECASE):
        return None
    if blocks_field(cleaned):
        return None
    if has_equation(strip_param_assignments(_without_charge_label(cleaned))):
        return None

    lower = cleaned.lower()
    givens = _magnetism_givens(cleaned, lower)
    current, radius = givens.current, givens.radius

    # "2000 turns per meter" is n = N/L. One metre of that winding is the
    # catalog's N and L, so B = μ0 n I. This has to run before the wire
    # branch, which declines any other "magnetic field" that also has a length.
    if givens.field is None and "solenoid" in lower and current is not None:
        density = re.search(
            rf"({NUMBER})\s*turns?\s+per\s+met(?:er|re)\b",
            cleaned,
            re.IGNORECASE,
        )
        if density is not None:
            return PhysicsIntent(
                kind="magnetism",
                physics_op="solenoid_field",
                physics_params={"turns": float(density.group(1)), "I": current[0], "L": 1.0},
                physics_units={"turns": "", "I": current[1] or "A", "L": "m"},
                operation="solve",
            )

    # Field around a long straight wire: B = mu0 I / (2 pi r).
    if (
        givens.field is None
        and "magnetic field" in lower
        and current is not None
        and radius is not None
    ):
        if not any(word in lower for word in ("straight wire", "long wire", "from a wire")):
            return None
        return PhysicsIntent(
            kind="magnetism",
            physics_op="magnetic_field_wire",
            physics_params={"I": current[0], "r": radius[0]},
            physics_units={"I": current[1] or "A", "r": radius[1] or "m"},
            operation="solve",
        )

    if givens.field is None:
        return None
    return _stated_field_intent(cleaned, lower, givens, givens.field)


def _stated_field_intent(
    cleaned: str, lower: str, givens: _MagnetismGivens, field: _Value
) -> PhysicsIntent | None:
    """A law that takes the stated field: a particle's path radius, a rod's motional emf,
    the force on a moving charge or on a current, or the flux through an area."""
    charge, speed, mass = givens.charge, givens.speed, givens.mass
    current, length, area = givens.current, givens.length, givens.area
    # Radius of a charged particle's circular path in a perpendicular field.
    if "radius" in lower and charge is not None and speed is not None and mass is not None:
        return PhysicsIntent(
            kind="magnetism",
            physics_op="charged_particle_radius",
            physics_params={
                "m": mass[0],
                "v": speed[0],
                "Q": abs(charge[0]),
                "b_field": field[0],
            },
            physics_units={
                "m": mass[1] or "kg",
                "v": speed[1] or "m/s",
                "Q": charge[1] or "C",
                "b_field": field[1] or "T",
            },
            operation="solve",
        )

    # Motional emf for perpendicular field, rod, and motion.
    if "emf" in lower and speed is not None and length is not None:
        if "perpendicular" not in lower:
            return None
        return PhysicsIntent(
            kind="magnetism",
            physics_op="motional_emf",
            physics_params={"b_field": field[0], "wire_L": length[0], "v": speed[0]},
            physics_units={
                "b_field": field[1] or "T",
                "wire_L": length[1] or "m",
                "v": speed[1] or "m/s",
            },
            operation="solve",
        )

    # F = q v B, checked before F = B I L: a moving charge names both.
    if charge is not None and speed is not None:
        params = {"Q": charge[0], "v": speed[0], "b_field": field[0]}
        units = {
            "Q": charge[1] or "C",
            "v": speed[1] or "m/s",
            "b_field": field[1] or "T",
        }
        return _field_law(cleaned, "magnetic_force_charge", params, units)

    if current is not None and length is not None:
        params = {"I": current[0], "wire_L": length[0], "b_field": field[0]}
        units = {
            "I": current[1] or "A",
            "wire_L": length[1] or "m",
            "b_field": field[1] or "T",
        }
        return _field_law(cleaned, "magnetic_force_wire", params, units)

    if area is not None:
        params = {"area": area[0], "b_field": field[0]}
        units = {"area": area[1] or "m^2", "b_field": field[1] or "T"}
        return _field_law(cleaned, "magnetic_flux", params, units)
    return None


_PARALLEL_FIELD = re.compile(
    rf"\b(?:(?P<anti>anti[- ]?)?parallel (?:to|with)|along|(?P<opposite>opposite to))\s+"
    rf"(?:(?:a|an|the|uniform)\s+)*(?:{NUMBER}\s*(?:{_TESLA})\s+)?"
    r"(?:(?:uniform|magnetic)\s+)*field\b",
    re.I,
)


# "A field parallel to its velocity" says the same of the two the other way round. It is no
# right angle, so the law at 90 degrees never answers it.
_FIELD_ALONG_CARRIER = re.compile(
    r"\bfields?\b[^.;?!]{0,40}\b(?:(?:anti[- ]?)?parallel\s+(?:to|with)|along|opposite\s+to"
    r"|in\s+the\s+(?:same\s+)?direction\s+(?:as|of))\s+(?:the\s+|its\s+|their\s+|this\s+)?"
    r"(?:\w+(?:['\u2019]s)?\s+){0,3}?(?:velocity|speed|motion|travel|path|wires?|conductor|rod"
    r"|currents?|charges?|particles?|protons?|electrons?|field\s+lines?)\b",
    re.I,
)


# "30 degrees north of east", "30° above the horizontal", "30° from the x-axis": a heading or
# a slope, never the angle between the carrier and the field.
_HEADING_ANGLE = re.compile(
    rf"{DECIMAL}\s*{DEGREE_WORD}\s*(?:(?:due\s+)?(?:north|south|east|west)\b|(?:above|below|from"
    r"|to|with|off)\s+(?:the\s+)?(?:horizontal|vertical|(?:[+-]|positive\s+|negative\s+)?[xyz]\b"
    r"|(?:due\s+)?(?:north|south|east|west)\b))",
    re.I,
)


def _field_law(
    text: str, op: str, params: dict[str, float], units: dict[str, str]
) -> PhysicsIntent | None:
    """Both magnetic forces use the angle between the carrier and the field."""
    angle = _stated_angle(text)
    if op != "magnetic_flux":
        # Use the unsigned included angle in both the working and the magnitude.
        if angle:
            value, unit = angle
            period = math.tau if unit == "rad" else 360.0
            angle = (abs(math.remainder(value, period)), unit)
        if _HEADING_ANGLE.search(text) or (not angle and _FIELD_ALONG_CARRIER.search(text)):
            return None
        said = [
            (match, describes_carrier(text[: match.start()], wire=op == "magnetic_force_wire"))
            for match in _PARALLEL_FIELD.finditer(text)
        ]
        # "What is the force if the wire is parallel to the field?" asks about a setup the
        # givens do not state.
        if any(way == "supposed" for _match, way in said):
            return None
        parallel = next((match for match, way in said if way == "stated"), None)
        if parallel:
            if angle or re.search(
                r"\b(?:not|never|perpendicular|orthogonal|oblique\w*)\b", text, re.I
            ):
                return None
            angle = (180.0 if parallel["anti"] or parallel["opposite"] else 0.0, "deg")
        elif not angle and re.search(r"\boblique\w*\b", text, re.I):
            return None
    if angle is not None:
        params["angle"], units["angle"] = angle
    return PhysicsIntent(
        kind="magnetism",
        physics_op=op,
        physics_params=params,
        physics_units=units,
        operation="solve",
    )
