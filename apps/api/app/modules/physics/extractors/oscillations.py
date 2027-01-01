"""Oscillations: Hooke's law, springs, pendulums and simple harmonic motion."""

from __future__ import annotations

import re
from typing import Literal

from app.modules.physics.catalog.spring import ENERGY_BALANCE, OTHER_PENDULUMS
from app.modules.physics.extractors.assignments import strip_param_assignments
from app.modules.physics.extractors.cues import (
    has_cue,
)
from app.modules.physics.extractors.stated_values import find_value_with_specific_unit
from app.modules.physics.extractors.surface_gravity import EARTH_G, detect_gravity
from app.modules.physics.extractors.unit_patterns import (
    DECIMAL,
    LENGTH_UNIT_PATTERN,
    MASS_UNITS,
)
from app.modules.physics.extractors.written_unit import written_unit
from app.modules.physics.givens import scan_givens
from app.modules.physics.schemas import PhysicsIntent
from app.services.law_binding.words import word_pattern
from app.services.text.text_match import has_equation

_SPRING_CUES = (
    "hooke",
    "spring constant",
    "simple harmonic",
    "oscillation",
    "oscillating",
    "oscillates",
)

_SPRING_CUE_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bspring\b.{0,80}?(?:(?<!\d)\d+\s*N/m|\bk\s*=)", re.IGNORECASE),
    re.compile(r"(?:(?<!\d)\d+\s*N/m|\bk\s*=).{0,80}?\bspring\b", re.IGNORECASE),
)

_SPRING_K_RE = re.compile(r"\bk\s*=\s*(-?\d+(?:\.\d+)?)", re.IGNORECASE)

# A stiffness as the givens scan writes its dimension: N/m is kg/s².
_STIFFNESS = "[mass]^1 * [time]^-2"

_DISPLACEMENT_KEYWORDS = (
    "stretched",
    "compressed",
    "extended",
    "displacement",
    "amplitude",
    "extension",
    "by",
)

_PENDULUM_CUE_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bpendulum\b.{0,80}?\d\s*(?:centimet(?:er|re)s?|met(?:er|re)s?|cm|m)\b", re.I),
    re.compile(r"\d\s*(?:centimet(?:er|re)s?|met(?:er|re)s?|cm|m)\b.{0,80}?\bpendulum\b", re.I),
)

_PENDULUM_PERIOD_RE = re.compile(
    r"\bperiod\b|\bhow long\b|\btime\s+for\s+(?:one|a)\b",
    re.IGNORECASE,
)


def _extract_pendulum_intent(cleaned: str) -> PhysicsIntent | None:
    lower = cleaned.lower()
    # Another pendulum is another formula: read here, it is answered with the simple
    # pendulum's length (one list with the catalog's laws, ``OTHER_PENDULUMS``).
    if any(word_pattern(kind).search(lower) for kind in OTHER_PENDULUMS):
        return None
    if not has_cue(lower, (), _PENDULUM_CUE_RES):
        return None
    if not _PENDULUM_PERIOD_RE.search(cleaned):
        return None
    if has_equation(strip_param_assignments(cleaned)):
        return None

    length = find_value_with_specific_unit(
        cleaned, LENGTH_UNIT_PATTERN, ("pendulum", "length", "long", "string", "cord")
    )
    if length is None:
        return None

    params: dict[str, float] = {"L": length[0]}
    units: dict[str, str] = {"L": length[1] or "m"}
    gravity = detect_gravity(cleaned)
    if gravity != EARTH_G:
        params["g"], units["g"] = gravity, "m/s^2"
    return PhysicsIntent(
        kind="spring",
        physics_op="pendulum_period",
        physics_params=params,
        physics_units=units,
        operation="solve",
    )


_SHM_FREQUENCY_RE = re.compile(
    r"\bfrequency\b.{0,80}?\bperiod\b|\bperiod\b.{0,80}?\bfrequency\b",
    re.IGNORECASE,
)

_SHM_MAX_SPEED_RE = re.compile(
    r"\b(?:max(?:imum)?|peak)\s+(?:speed|velocity)\b.{0,80}?\bamplitude\b"
    r"|\bamplitude\b.{0,80}?\b(?:max(?:imum)?|peak)\s+(?:speed|velocity)\b",
    re.IGNORECASE,
)

_SHM_CUE_RES: tuple[re.Pattern[str], ...] = (_SHM_FREQUENCY_RE, _SHM_MAX_SPEED_RE)

_MOTION_ASK_RE = re.compile(
    r"\b(?:max(?:imum)?|peak|greatest|top|highest)\s+(?:speed|velocity|acceleration)\b"
    r"|\bhow\s+fast\b",
    re.IGNORECASE,
)

_SHM_TIME_UNITS = r"seconds?|secs?|sec|s|milliseconds?|ms|minutes?|mins?|min"

_ANGULAR_FREQ_RE = re.compile(
    rf"({DECIMAL})\s*(?:rad(?:ians?)?\s*(?:/|per)\s*s(?:ec(?:ond)?s?)?)",
    re.IGNORECASE,
)


def _extract_shm_intent(cleaned: str) -> PhysicsIntent | None:
    lower = cleaned.lower()
    if not has_cue(lower, (), _SHM_CUE_RES):
        return None
    # f = 1/T is the same arithmetic for an oscillator and a wave, but the kind
    # should say which was asked about. Waves runs later, so defer explicitly.
    if "wave" in lower:
        return None
    if has_equation(strip_param_assignments(cleaned)):
        return None

    if _SHM_MAX_SPEED_RE.search(cleaned):
        amplitude = find_value_with_specific_unit(
            cleaned, LENGTH_UNIT_PATTERN, ("amplitude",), require_keyword=True
        )
        omega = _ANGULAR_FREQ_RE.search(cleaned)
        if amplitude is None or omega is None:
            return None
        params = {"amplitude": amplitude[0], "omega": float(omega.group(1))}
        units = {"amplitude": amplitude[1] or "m", "omega": "rad/s"}
        if "spring" in lower:
            # Drawn on a spring only when it is on one (``catalog/spring.py``).
            params["on_spring"], units["on_spring"] = 1.0, ""
        return PhysicsIntent(
            kind="spring",
            physics_op="shm_max_speed",
            physics_params=params,
            physics_units=units,
            operation="solve",
        )

    period = find_value_with_specific_unit(
        cleaned, _SHM_TIME_UNITS, ("period",), require_keyword=True
    )
    if period is None:
        return None
    params = {"period": period[0]}
    units = {"period": period[1] or "s"}
    if "spring" in lower:
        # A period alone is any oscillation's: drawn on a spring only when it is on one.
        params["on_spring"], units["on_spring"] = 1.0, ""
    return PhysicsIntent(
        kind="spring",
        physics_op="shm_frequency",
        physics_params=params,
        physics_units=units,
        operation="solve",
    )


def _spring_constant(cleaned: str) -> tuple[float, str] | None:
    """The spring constant with the unit it is written in, as the givens scan reads it.

    A stiffness in any unit the shared table reads ("2 kN/m", "50 N/cm"), else the
    number after "k =" with whatever unit follows it ("k = 200" alone is in N/m). The
    unit after "k =" was taken for N/m: "k = 2 kN/m" answered 0.06 N for 60 N (audit
    2026-11-07).
    """
    for given in scan_givens(cleaned):
        if given.dimension == _STIFFNESS:
            return given.value, given.unit
    assigned = _SPRING_K_RE.search(cleaned)
    if assigned is None:
        return None
    return float(assigned.group(1)), written_unit(cleaned, assigned.end(1), "k") or "N/m"


def _extract_spring_intent(cleaned: str) -> PhysicsIntent | None:
    lower = cleaned.lower()
    if not has_cue(lower, _SPRING_CUES, _SPRING_CUE_RES):
        return None
    # Conservation and the work-energy theorem name a speed, not ½kx².
    # The energy extractor owns those sentences.
    if any(word_pattern(phrase).search(lower) for phrase in ENERGY_BALANCE):
        return None
    # Strip "k = 200" before the algebra check: it is a known, not an equation
    # to solve. Without this the whole question is read as algebra — which is
    # what happened before this extractor existed.
    if has_equation(strip_param_assignments(_SPRING_K_RE.sub("", cleaned))):
        return None
    # A speed or an acceleration is asked, which none of the laws below give:
    # "oscillates with amplitude 5 cm. max speed?" was answered with the period.
    if _MOTION_ASK_RE.search(cleaned):
        return None

    stiffness = _spring_constant(cleaned)
    if stiffness is None:
        return None

    displacement = find_value_with_specific_unit(
        cleaned, LENGTH_UNIT_PATTERN, _DISPLACEMENT_KEYWORDS
    )
    # "A 250 g mass hangs on a spring" is a mass in grams.
    mass = find_value_with_specific_unit(cleaned, MASS_UNITS, ("mass", "object", "body", "block"))

    # f = (1/2π)√(k/m) is the period law asked for the frequency. Returning
    # the period makes the ask guard drop the question.
    asks_frequency = "frequency" in lower and "period" not in lower and "angular" not in lower
    op: Literal["spring_force", "spring_energy", "shm_period", "shm_frequency"]
    if asks_frequency:
        op = "shm_frequency"
        if mass is None:
            return None
    elif "period" in lower or "oscillat" in lower or "simple harmonic" in lower:
        op = "shm_period"
        if mass is None:
            return None
    elif "energy" in lower:
        op = "spring_energy"
        if displacement is None:
            return None
    elif "force" in lower:
        op = "spring_force"
        if displacement is None:
            return None
    else:
        return None

    params: dict[str, float] = {"k": stiffness[0]}
    units: dict[str, str] = {"k": stiffness[1]}
    if op == "shm_period" and displacement is not None:
        from app.modules.physics.scene_drawing.guards import swings_from_unloaded_length

        if swings_from_unloaded_length(cleaned):
            displacement = None  # the period holds; the swing is not the stated stretch
    if displacement is not None and op != "shm_frequency":
        # An oscillation's displacement is its swing, the amplitude (``catalog/spring.py``).
        name = "amplitude" if op == "shm_period" else "x"
        params[name] = displacement[0]
        units[name] = displacement[1] or "m"
    if mass is not None:
        params["m"] = mass[0]
        units["m"] = mass[1] or "kg"
    return PhysicsIntent(
        kind="spring",
        physics_op=op,
        physics_params=params,
        physics_units=units,
        operation="solve",
    )
