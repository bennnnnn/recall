"""Constant acceleration in a straight line (SUVAT) for any one unknown."""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.modules.physics.ask import ask_clause, asked_phrases
from app.modules.physics.catalog.suvat import TWO_BODIES
from app.modules.physics.extractors.assignments import strip_param_assignments
from app.modules.physics.extractors.cues import (
    has_cue,
)
from app.modules.physics.extractors.stated_values import (
    find_value_with_specific_unit,
    ordered_values,
)
from app.modules.physics.extractors.unit_patterns import (
    LENGTH_UNIT_PATTERN,
    NUMBER,
    VELOCITY_UNIT_PATTERN,
)
from app.modules.physics.givens import scan_givens
from app.modules.physics.motion import interval_motion, rate_action, read_motion
from app.modules.physics.schemas import PhysicsIntent
from app.services.law_binding.units import dimension_of
from app.services.law_binding.words import word_pattern
from app.services.text.text_match import has_equation

_SUVAT_CUES: tuple[str, ...] = ()

_SUVAT_CUE_RES: tuple[re.Pattern[str], ...] = (
    # "accelerates ... at 3 m/s^2", and the same reading written backwards.
    re.compile(r"\b(?:ac|de)celerat\w*\b.{0,60}?\d\s*m/s\^?2", re.IGNORECASE),
    re.compile(r"\d\s*m/s\^?2.{0,60}?\b(?:ac|de)celerat\w*\b", re.IGNORECASE),
    # A rest state at one end and a speed at the other: "from rest ... 20 m/s",
    # "12 m/s to rest". This is the shape that carries no acceleration at all
    # (s = ½(u+v)t), so it cannot be found by looking for m/s².
    re.compile(
        rf"\b(?:from|at)\s+rest\b.{{0,80}}?\d\s*(?:{VELOCITY_UNIT_PATTERN})\b", re.IGNORECASE
    ),
    re.compile(
        rf"\d\s*(?:{VELOCITY_UNIT_PATTERN})\b.{{0,80}}?\bto\s+(?:rest|a\s+(?:stop|halt))\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:constant|uniform)\s+(?:ac|de)celeration\b", re.IGNORECASE),
    # "travelling 20 m/s takes 5 s to stop": the stop is the end of a deceleration.
    re.compile(rf"\d\s*(?:{VELOCITY_UNIT_PATTERN})\b.{{0,80}}?\bto\s+stop\b", re.IGNORECASE),
    re.compile(r"\bslows?\b.{0,80}?\d\s*m/s\^?2", re.IGNORECASE),
    re.compile(
        rf"\d\s*(?:{VELOCITY_UNIT_PATTERN})\b.{{0,80}}?\d\s*(?:{VELOCITY_UNIT_PATTERN})\b"
        r".{0,80}?\d\s*(?:seconds?|secs?|sec|s)\b.{0,80}?\bacceleration\b",
        re.IGNORECASE,
    ),
)

_SPEED = rf"{NUMBER}\s*(?:{VELOCITY_UNIT_PATTERN})(?![\w^²/])"
# The change a speed is stated after: "after accelerating", "after braking", "after 5 s".
_CHANGE = (
    r"(?:(?:ac|de)celerat\w*|brak\w*|speeding\s+up|slowing(?:\s+down)?"
    r"|\d+(?:\.\d+)?\s*(?:s|secs?|seconds?)\b)"
)
# A verb of the change itself, said before the speed it ends at.
_CHANGE_VERB = r"\b(?:(?:ac|de)celerat|brak|slow)\w*"
# A state at a time: "is moving at", "was going", "is doing".
_STATE = (
    r"\b(?:is|was)\s+(?:(?:moving|going|travell?ing|doing|running|driving|riding)\s+)?(?:at\s+)?"
)
# A lone speed the question says it ends at: "accelerates ... and reaches 18 m/s",
# "ends at 12 m/s", "accelerates ... and is then going 30 m/s", "is going 30 m/s after
# accelerating for 5 s", "After accelerating for 5 s it is moving at 30 m/s". That is v:
# read as u, the car going 30 m/s after 5 s at 4 m/s² had covered 200 m instead of
# 100 m. "Now" or "then" marks the end only after the change is said ("is now travelling
# at 15 m/s. It accelerates ..." starts at 15), and a speed "from" or "at" which the
# change happens is its start. A question for v that states it has nothing left to solve.
_FINAL_SPEED_RE = re.compile(
    r"\b(?:reach(?:es|ed|ing)?|final\s+(?:speed|velocity)(?:\s+(?:of|is))?|up\s+to|until\s+it\s+reaches"
    r"|(?:ends?|ending|finish(?:es)?|finishing)\s+(?:up\s+)?at|hits)"
    rf"\s+(?:a\s+(?:speed|velocity)\s+of\s+)?{_SPEED}"
    # The change may be said in the sentence before: "accelerates ... for 5 s. It is then
    # moving at 30 m/s", "Its speed is now 20 m/s".
    rf"|{_CHANGE_VERB}[^?!]*?\b(?:(?:is|was)\s+(?:then|now)\s+(?:going|moving|travell?ing"
    rf"|doing)(?:\s+at)?|(?:then|now)\s+(?:has|had)\s+a\s+(?:speed|velocity)\s+of"
    rf"|(?:speed|velocity)\s+(?:is|was)\s+(?:then|now))\s+{_SPEED}"
    rf"|{_SPEED}\s+after\s+{_CHANGE}"
    rf"|(?:^|[.?!]\s+)after\s+{_CHANGE}(?:[^.?!]|(?<=\d)\.(?=\d))*?{_STATE}{_SPEED}"
    r"(?![^.?!]*\b(?:(?:ac|de)celerat|brak|slow))",
    re.IGNORECASE,
)

# Speeding up and then braking: two intervals with their own accelerations.
_TWO_CHANGES = re.compile(
    r"(?<!de)\baccelerat\w*\b[^?]*?\b(?:then\s+)?(?:brak(?:es|ing)\s+at|decelerat\w*\s+at)\b"
)

_DECELERATION_RE = re.compile(
    r"\bdecelerat\w*\b|\bslow(?:s|ing|ed)?\s+(?:down\b|at\b)", re.IGNORECASE
)

_SUVAT_TIME_UNITS = r"seconds?|secs?|sec|s|minutes?|mins?|min|hours?|hrs?|hr|h"

_PHRASE_OP = {
    "distance": "suvat_distance",
    "displacement": "suvat_distance",
    "how far": "suvat_distance",
    "length": "suvat_distance",
    "velocity": "suvat_velocity",
    "speed": "suvat_velocity",
    "how fast": "suvat_velocity",
    "acceleration": "suvat_acceleration",
    "deceleration": "suvat_acceleration",
    "time": "suvat_time",
    "how long": "suvat_time",
    "how much time": "suvat_time",
    "time taken": "suvat_time",
    "stopping time": "suvat_time",
}
_WANTED = {
    "suvat_velocity": "v",
    "suvat_distance": "d",
    "suvat_time": "t",
    "suvat_acceleration": "a",
}
# The input sets each operation can solve. A multipart question is verified only
# when every asked unknown is one of these and the remaining givens cover it.
_DETERMINED: dict[str, tuple[frozenset[str], ...]] = {
    "suvat_velocity": (frozenset("uat"), frozenset("uad"), frozenset("udt")),
    "suvat_distance": (
        frozenset("uat"),
        frozenset("uva"),
        frozenset("uvt"),
        frozenset("vat"),
    ),
    "suvat_time": (frozenset("uva"), frozenset("uad"), frozenset("uvd")),
    "suvat_acceleration": (frozenset("uvt"), frozenset("uvd"), frozenset("udt")),
}


def _listed_unknowns(phrases: Sequence[str]) -> list[str] | None:
    """The SUVAT unknowns named together.

    None means another topic is in the list, so the whole question stays
    unverified. An empty list means the phrases are not SUVAT nouns and the
    older wording patterns still apply.
    """
    ops: list[str] = []
    foreign = False
    for phrase in phrases:
        op = _PHRASE_OP.get(phrase)
        if op is None:
            foreign = True
            continue
        if op not in ops:
            ops.append(op)
    if foreign:
        return None if ops else []
    return ops


def _determined(op: str, params: dict[str, float]) -> bool:
    known = set(params)
    return any(need <= known for need in _DETERMINED[op])


_SUVAT_UNKNOWN_RES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "suvat_distance",
        re.compile(
            r"\bdisplacement\b|\bhow far\b|\bwhat distance\b"
            r"|\bdistance (?:does|do|is|will|travel|cover)"
            r"|\bdistance travell?ed\b|\bhow much (?:distance|ground)\b|\bfind the distance\b",
            re.IGNORECASE,
        ),
    ),
    (
        "suvat_velocity",
        re.compile(
            r"\bfinal (?:velocity|speed)\b|\bhow fast\b|\bwhat (?:is its |is the )?"
            r"(?:velocity|speed)\b|\bfind the (?:velocity|speed)\b|\bspeed (?:does|will|is)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "suvat_acceleration",
        re.compile(
            r"\bwhat (?:is the |was the )?(?:ac|de)celeration\b|\bfind the (?:ac|de)celeration\b"
            r"|\bhow (?:quickly|rapidly) (?:does|did) it (?:ac|de)celerate\b",
            re.IGNORECASE,
        ),
    ),
    (
        "suvat_time",
        re.compile(
            r"\bhow long\b|\bhow much time\b|\bwhat time\b|\bfind the time\b"
            r"|\btime (?:does|will|is) it take\b|\bstopping time\b|\btime to stop\b",
            re.IGNORECASE,
        ),
    ),
)


def _not_one_interval(lower: str) -> bool:
    """Two moving bodies' speeds are not one body's u and v, nor two intervals one interval
    ("accelerates for 5 s ... then brakes at 5 m/s²")."""
    return (
        any(word_pattern(phrase).search(lower) for phrase in TWO_BODIES)
        or _TWO_CHANGES.search(lower) is not None
    )


def _rest_at_an_end(cleaned: str) -> bool:
    """A speed with rest at one end: a change with no acceleration stated, however the rest
    is said ("stops after 5 s", "to a standstill", "initially stationary")."""
    motion = read_motion(cleaned)
    return (motion.starts_at_rest or motion.ends_at_rest) and bool(
        ordered_values(cleaned, VELOCITY_UNIT_PATTERN)
    )


def _extract_suvat_intent(cleaned: str) -> PhysicsIntent | None:
    lower = cleaned.lower()
    if not (
        _rest_at_an_end(cleaned)
        or has_cue(lower, _SUVAT_CUES, _SUVAT_CUE_RES)
        or (read_motion(cleaned).changes_speed and re.search(r"\d\s*m/s\^?2", lower))
    ):
        return None
    if _not_one_interval(lower):
        return None
    if has_equation(strip_param_assignments(cleaned)):
        return None

    asked = _asked_unknowns(cleaned)
    if asked is None:
        return None
    listed, unknown = asked
    givens = _suvat_givens(cleaned)
    if givens is None:
        return None
    params, units = givens

    # The unknown must not also be a given, and three of the other four are
    # needed to reach it — every SUVAT equation relates exactly four variables.
    if listed and len(listed) > 1:
        for op in listed:
            params.pop(_WANTED[op], None)
            units.pop(_WANTED[op], None)
        if len(listed) > 4 or any(not _determined(op, params) for op in listed):
            return None
        return PhysicsIntent(
            kind="suvat",
            physics_op=listed[0],
            physics_params=params,
            physics_units=units,
            operation="solve",
            # The ids are catalog strings; the model validates each one.
            requested_ops=listed,  # type: ignore[arg-type]
        )

    wanted = _WANTED[unknown]
    params.pop(wanted, None)
    units.pop(wanted, None)
    if len(params) < 3:
        return None

    return PhysicsIntent(
        kind="suvat",
        physics_op=unknown,
        physics_params=params,
        physics_units=units,
        operation="solve",
    )


def _asked_unknowns(cleaned: str) -> tuple[list[str], str] | None:
    """The unknowns the question lists, and the one it asks first; None when it asks
    none this reads."""
    clause = ask_clause(cleaned)
    if clause is None:
        return None
    # A stated displacement/final speed is a given, not an unknown. Read the
    # first requested noun before the fallback phrasings ("how far/long/fast").
    phrases = asked_phrases(cleaned)
    listed = _listed_unknowns(phrases) if phrases else []
    if listed is None:
        return None
    unknown = listed[0] if listed else None
    if unknown is None:
        matches = [
            (match.start(), op)
            for op, rx in _SUVAT_UNKNOWN_RES
            if (match := rx.search("find " + clause)) is not None
        ]
        unknown = min(matches)[1] if matches else None
    if unknown is None:
        return None
    return listed, unknown


def _suvat_givens(cleaned: str) -> tuple[dict[str, float], dict[str, str]] | None:
    """The stated u, v, a, t and s with their units; None when two unlabelled speeds
    leave which came first open."""
    params: dict[str, float] = {}
    units: dict[str, str] = {}

    # --- the two velocities, bound by written order -------------------------
    # "from 10 m/s to 30 m/s" reads left to right; a stated rest state at
    # either end fills the slot that has no number of its own.
    velocities = ordered_values(cleaned, VELOCITY_UNIT_PATTERN)
    if (
        len(velocities) > 1
        and re.search(r"\b(?:from|initial(?:ly)?)\b", cleaned, re.IGNORECASE) is None
    ):
        # Written order alone cannot identify which of two unlabeled speeds
        # came first ("has speeds 10 m/s and 30 m/s").
        return None
    motion = read_motion(cleaned)  # at rest at either end, however it is said
    starts_at_rest, ends_at_rest = motion.starts_at_rest, motion.ends_at_rest

    if starts_at_rest:
        params["u"], units["u"] = 0.0, "m/s"
        if velocities:
            params["v"], units["v"] = velocities[0]
    elif ends_at_rest:
        params["v"], units["v"] = 0.0, "m/s"
        if velocities:
            params["u"], units["u"] = velocities[0]
    elif len(velocities) == 1 and _FINAL_SPEED_RE.search(cleaned):
        params["v"], units["v"] = velocities[0]
    elif velocities:
        params["u"], units["u"] = velocities[0]
        if len(velocities) > 1:
            params["v"], units["v"] = velocities[1]

    # --- acceleration -------------------------------------------------------
    # "decelerates at 4 m/s^2" states a magnitude and a direction separately;
    # the sign lives in the word, not the number.
    accel = find_value_with_specific_unit(
        cleaned,
        r"m/s\^?2|m/s2",
        ("acceleration", "accelerates", "accelerating", "deceleration", "decelerates", "rate"),
    )
    if accel is not None:
        value, unit = accel
        rates = [g for g in scan_givens(cleaned) if g.dimension == dimension_of("m/s^2")]
        if len(rates) == 1:
            rate = rates[0]
            # A later action cannot reverse an earlier acceleration.
            action = rate_action(cleaned, 0, rate.start)
            change = interval_motion(cleaned, action, rate.end)
            signed = cleaned[rate.start : rate.end].startswith(("+", "-", "\u2212"))
            # Brakes never turn a body round, so a known final velocity gives the direction too.
            travel = params.get("u") or params.get("v", 0.0)
            value = change.acceleration(value, travel, signed=signed)
            if (
                not signed
                and not change.brakes
                and _DECELERATION_RE.search(cleaned[action : rate.start])
            ):
                value = -abs(value)
        params["a"], units["a"] = value, unit or "m/s^2"

    # --- time and distance --------------------------------------------------
    times = ordered_values(cleaned, _SUVAT_TIME_UNITS)
    if times:
        params["t"], units["t"] = times[0]
    distances = ordered_values(cleaned, LENGTH_UNIT_PATTERN)
    if distances:
        params["d"], units["d"] = distances[0]
    return params, units
