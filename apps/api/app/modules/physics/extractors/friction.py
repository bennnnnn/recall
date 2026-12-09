"""Friction extractors: f = muN, inclines, the slipping angle, minimum force."""

from __future__ import annotations

import re
from typing import Literal

from app.modules.physics.extractors.angles import INCLINE_ANGLE_RE
from app.modules.physics.extractors.assignments import strip_param_assignments
from app.modules.physics.extractors.cues import (
    COEFFICIENT_BETWEEN,
    COEFFICIENT_LEADS,
    FROM_REST_RE,
    MU_SUBSCRIPT,
    has_cue,
    mentions_no_friction,
    says_no_friction,
)
from app.modules.physics.extractors.stated_values import find_value_with_specific_unit
from app.modules.physics.extractors.surface_gravity import detect_gravity
from app.modules.physics.extractors.unit_patterns import (
    DEGREE_WORD,
    MASS_UNITS,
)
from app.modules.physics.schemas import PhysicsIntent
from app.services.text.text_match import has_equation

_FRICTION_CUES = (
    "normal force",
    "frictionless",
)

_FRICTION_SUBJECT = r"friction|frictional|incline|inclined|ramp"

_FRICTION_GIVEN = (
    r"coefficient|(?:\\?(?:\bmu|\u03bc)\s*+_?\s*+[sk]?\s*+(?:=|is))|"
    rf"(?<!\d)\d++\s*+{DEGREE_WORD}"
)

_FRICTION_CUE_RES: tuple[re.Pattern[str], ...] = (
    re.compile(rf"(?:{_FRICTION_SUBJECT}).{{0,80}}?(?:{_FRICTION_GIVEN})", re.IGNORECASE),
    re.compile(rf"(?:{_FRICTION_GIVEN}).{{0,80}}?(?:{_FRICTION_SUBJECT})", re.IGNORECASE),
    re.compile(
        r"\b(?:minimum|least|smallest)\s+(?:horizontal\s+)?force\b.{0,100}?"
        r"\b(?:mu|μ)\s*(?:=|is)\s*\d",
        re.IGNORECASE,
    ),
)

_FRICTION_FORCE_ASK_RE = re.compile(
    r"friction(?:al)?\s+force|force\s+of\s+friction"
    r"|(?:find|calculate|determine|compute|what\s+is)\s+the\s+friction\b",
    re.IGNORECASE,
)


_MU_RE = re.compile(
    rf"(?:coefficient\s+of\s+(?:kinetic\s+|static\s+)?friction{COEFFICIENT_BETWEEN}{COEFFICIENT_LEADS}"
    r"|coefficient\s*(?:of|=|is)?\s*"
    rf"|\bmu{MU_SUBSCRIPT}\s+is\s+|\bmu{MU_SUBSCRIPT}\s*=\s*"
    rf"|\u03bc{MU_SUBSCRIPT}\s+is\s+|\u03bc{MU_SUBSCRIPT}\s*=\s*)"
    r"(-?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)

_MU_STATIC_RE = re.compile(
    r"(?:\\?(?:\bmu|\u03bc)\s*_?\s*(?:s|\u209b)|"
    rf"coefficient\s+of\s+static\s+friction{COEFFICIENT_BETWEEN}|static\s+(?:coefficient\s+of\s+)?friction|"
    r"static\s+friction\s+coefficient)"
    rf"{COEFFICIENT_LEADS}(-?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)

_MU_KINETIC_RE = re.compile(
    r"(?:\\?(?:\bmu|\u03bc)\s*_?\s*(?:k|\u2096)|"
    rf"coefficient\s+of\s+kinetic\s+friction{COEFFICIENT_BETWEEN}|kinetic\s+(?:coefficient\s+of\s+)?friction)"
    rf"{COEFFICIENT_LEADS}(-?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)


_MU_ASK_RE = re.compile(
    r"(?:what|find|calculate|determine|compute)\b[^.?!]{0,40}?"
    r"\bcoefficient\s+of\s+(?:kinetic\s+|static\s+)?friction\b"
    r"|\bcoefficient\s+of\s+(?:kinetic\s+|static\s+)?friction\s*\?",
    re.IGNORECASE,
)

_SLIPPING_RE = re.compile(
    r"\bstarts?\s+to\s+(?:slide|slip|move)\b|\bbegins?\s+to\s+(?:slide|slip|move)\b"
    r"|\bslipping\s+begins?\b|\bjust\s+(?:slides?|slips?|begins)\b"
    r"|\bslides?\s+(?:at|when|down\s+a)\b|\bon\s+the\s+point\s+of\b"
    r"|\bjust\s+prevents?\s+(?:it\s+from\s+)?slid(?:e|ing)\b",
    re.IGNORECASE,
)

_SLIDING_ASK_RE = re.compile(
    r"\b(?:does|did|will|would|can|could|whether)\b[^.?!]{0,80}?"
    r"\b(?:slide|slid(?:e|es|ing)?|slip(?:s|ped|ping)?|mov(?:e|es|ing))\b"
    r"|\b(?:start|starts|started|begin|begins|began)\s+(?:to\s+)?"
    r"(?:slide|slid(?:e|es|ing)?|slip(?:s|ped|ping)?|mov(?:e|es|ing))\b",
    re.IGNORECASE,
)

_MIN_FORCE_ASK_RE = re.compile(
    r"\bminimum\s+force\b|\bleast\s+force\b|\bsmallest\s+force\b"
    r"|\bforce\s+(?:is\s+)?(?:needed|required)\s+to\s+(?:start|move|push|pull|budge)\b"
    r"|\bforce\s+to\s+(?:start|move|push|pull|budge)\b",
    re.IGNORECASE,
)

_REST = re.compile(r"\b(?:rests|resting|stationary|at rest|equilibrium)\b", re.IGNORECASE)
_UPHILL = re.compile(r"\b(?:moves?|moving|slides?|sliding|travell?ing)\s+up\b", re.IGNORECASE)
_MOVING = re.compile(r"\b(?:moves?|moving|slides?|sliding|travell?ing)\b", re.IGNORECASE)


def states_kinetic_and_static(text: str) -> bool:
    """The question states both a kinetic and a static coefficient ("μₖ = 0.20 and μₛ =
    0.70")."""
    return _MU_KINETIC_RE.search(text) is not None and _MU_STATIC_RE.search(text) is not None


# The laws whose result takes a coefficient that the question can leave open. A normal force
# takes none; whether a block starts to slide is μs against tan θ by definition, the static
# coefficient read by name (``incline_sliding``, as on main).
_TAKES_MU = frozenset({"incline_acceleration", "friction_force", "minimum_force"})


def extract_friction_intent(cleaned: str) -> PhysicsIntent | None:
    """Friction's reading, refused for a law that takes a coefficient when the question
    leaves open which one: both a kinetic and a static one stated (whether a released block
    slides, or a push starts or keeps it moving, is the question; reading either one from the
    words gave verified wrong answers, review of #2613), or a frictionless surface beside a
    stated coefficient ("down a rough incline, μk = 0.25, then onto a frictionless floor": the
    incline was read as frictionless). A normal force takes no coefficient and stands, and so
    does whether a block starts to slide, which takes μs by name."""
    intent = _extract_friction_intent(cleaned)
    if intent is None or intent.physics_op not in _TAKES_MU:
        return intent
    # Any surface said to have none beside a stated coefficient: which surface the coefficient
    # is for is open ("a rough incline, μk = 0.25, then onto a frictionless floor", "a smooth
    # table, then an incline where μk is 0.2").
    frictionless = mentions_no_friction(cleaned) and _MU_RE.search(cleaned) is not None
    return None if frictionless or states_kinetic_and_static(cleaned) else intent


_FrictionOp = Literal[
    "friction_force",
    "normal_force",
    "incline_acceleration",
    "friction_coefficient",
    "minimum_force",
    "incline_sliding",
]


def _extract_friction_intent(cleaned: str) -> PhysicsIntent | None:
    lower = cleaned.lower()
    if not has_cue(lower, _FRICTION_CUES, _FRICTION_CUE_RES):
        return None
    if "net force" in lower:
        # A different quantity. The force extractor refuses it via
        # _UNSUPPORTED_FORCE_CONTEXT rather than guessing, which is right.
        return None
    without_coefficients = _MU_RE.sub("", _MU_STATIC_RE.sub("", _MU_KINETIC_RE.sub("", cleaned)))
    if has_equation(strip_param_assignments(without_coefficients)):
        return None

    mass = find_value_with_specific_unit(
        cleaned, MASS_UNITS, ("mass", "block", "box", "crate", "object", "body")
    )

    # "frictionless", "with no friction", "neglect friction", "a smooth slope": μ = 0.
    frictionless = says_no_friction(cleaned)
    mu_match = _MU_RE.search(cleaned)
    mu = 0.0 if frictionless else (float(mu_match.group(1)) if mu_match else None)

    angle_match = INCLINE_ANGLE_RE.search(cleaned)
    angle = float(angle_match.group(1)) if angle_match else 0.0

    decided = _friction_op(cleaned, lower, mass, mu, angle)
    if decided is None:
        return None
    op, mu = decided

    params: dict[str, float] = {"angle": angle, "g": detect_gravity(cleaned)}
    units: dict[str, str] = {
        "angle": "rad" if re.search(r"\b(?:rad|radians)\b", lower) else "deg",
        "g": "m/s^2",
    }
    # For `friction_coefficient` mu is the answer, not a given, so there is
    # none to pass. Every other op has already refused a missing one above.
    if op == "incline_sliding":
        params["mu_s"] = mu if mu is not None else 0.0
        units["mu_s"] = ""
    elif mu is not None:
        params["mu"] = mu
        units["mu"] = ""
    if mass is not None:
        params["m"] = mass[0]
        units["m"] = mass[1] or "kg"
    if op == "normal_force" and angle != 0.0 and not frictionless:
        # The diagram of a block resting on a slope shows what holds it there.
        if _REST.search(cleaned) is not None and _MOVING.search(cleaned) is None:
            params["static_equilibrium"] = 1.0
            units["static_equilibrium"] = ""
    if op in {"friction_force", "incline_acceleration"}:
        flags = _motion_flags(cleaned, lower, frictionless)
        if flags is None:
            return None
        params.update(flags)
        units.update(dict.fromkeys(flags, ""))
    return PhysicsIntent(
        kind="friction",
        physics_op=op,
        physics_params=params,
        physics_units=units,
        operation="solve",
    )


def _friction_op(
    cleaned: str,
    lower: str,
    mass: tuple[float, str] | None,
    mu: float | None,
    angle: float,
) -> tuple[_FrictionOp, float | None] | None:
    """The asked law and the coefficient it takes (the static one for whether a block
    slides); None when the question leaves out what that law needs."""
    # "frictionless", "with no friction", "neglect friction", "a smooth slope": μ = 0.
    frictionless = says_no_friction(cleaned)
    static_mu_match = _MU_STATIC_RE.search(cleaned)
    wants_normal = "normal force" in lower
    wants_acceleration = "acceleration" in lower or "accelerate" in lower
    wants_friction = _FRICTION_FORCE_ASK_RE.search(cleaned) is not None and not frictionless
    wants_coefficient = _MU_ASK_RE.search(cleaned) is not None
    wants_min_force = _MIN_FORCE_ASK_RE.search(cleaned) is not None
    wants_sliding = _SLIDING_ASK_RE.search(cleaned) is not None

    op: _FrictionOp
    if wants_coefficient:
        # mu = tan(theta) holds only at the angle where it *starts* to slide.
        # On any other incline the angle says nothing about mu, so the slipping
        # wording is required rather than assumed.
        op = "friction_coefficient"
        if angle == 0.0 or mu is not None or not _SLIPPING_RE.search(cleaned):
            return None
    elif wants_min_force:
        op = "minimum_force"
        if mass is None or mu is None:
            return None
        if angle != 0.0:
            # On a slope the minimum force is mu*m*g*cos(t) + m*g*sin(t), a
            # different formula. Not solved here, so not guessed at either.
            return None
    elif wants_acceleration:
        op = "incline_acceleration"
        # No mass requirement here, and that is the point: a = g(sin t - mu cos t)
        # is mass-independent, which is the whole reason the incline result is
        # worth teaching. Demanding a mass would reject the textbook phrasing
        # ("a block on a frictionless 30 degree incline") that omits it.
        if mu is None:
            # Without a coefficient this is only solvable if it is stated to be
            # frictionless — otherwise the answer needs a number nobody gave.
            return None
        if angle == 0.0:
            # "acceleration" with no incline angle is an F = ma question, not
            # this one. Leave it for the force extractor.
            return None
    elif wants_sliding:
        op = "incline_sliding"
        if angle == 0.0:
            return None
        if static_mu_match is None:
            # Neither a kinetic nor an unqualified coefficient establishes
            # the maximum static friction available before motion starts.
            return None
        mu = float(static_mu_match.group(1))
    elif wants_normal:
        op = "normal_force"
        if mass is None:
            return None
        # N = mg cos(theta) needs no coefficient. One that was never stated
        # must not show as a given: "rests on a 30° incline" is not "μ = 0".
    elif wants_friction:
        op = "friction_force"
        # A block at rest on a slope is held by mg sin(theta) of static
        # friction, whatever the coefficient. Only a sliding block needs one.
        held = (
            mu is None
            and angle != 0.0
            and _REST.search(cleaned) is not None
            and FROM_REST_RE.search(cleaned) is None
            and _MOVING.search(cleaned) is None
        )
        if mass is None or (mu is None and not held):
            return None
    else:
        return None
    return op, mu


def _motion_flags(cleaned: str, lower: str, frictionless: bool) -> dict[str, float] | None:
    """Whether the block rests, slides (and which way) or was released from rest, as the
    solver's flags; None when the question says it both rests and moves."""
    flags: dict[str, float] = {}
    initially_at_rest = FROM_REST_RE.search(cleaned) is not None
    at_rest = _REST.search(cleaned) is not None and not initially_at_rest
    moving = _MOVING.search(cleaned) is not None
    kinetic = "kinetic" in lower
    static = "static" in lower
    limiting = any(word in lower for word in ("maximum", "limiting", "starts to", "just slides"))
    if (at_rest and (moving or kinetic)) or (static and moving):
        return None
    if (at_rest or static) and not limiting and not frictionless:
        # A second horizontal/applied force needs another force balance.
        if re.search(r"\b(?:push|pull|applied|external)\w*\b", cleaned, re.IGNORECASE):
            return None
        flags["static_equilibrium"] = 1.0
    if moving or kinetic:
        flags["motion_sign"] = -1.0 if _UPHILL.search(cleaned) else 1.0
    if initially_at_rest:
        flags["released_from_rest"] = 1.0
    return flags
