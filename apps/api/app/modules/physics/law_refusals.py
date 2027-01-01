"""What rules a filled law out before it is solved, read from the question's own words.

Each is a question the law does not describe, whichever reader filled it:

- a stated value no such quantity takes (``law_binding.domains``): "a -5 Ω resistor" was
  verified as -2 A (audit 2026-11-13);
- a value named as a quantity none of the law's inputs of its kind is
  (``law_binding.labels``): the SUVAT reader read "an average speed of 12 m/s over 30 s" as
  a final speed, 180 m for 360, and the pendulum reader a bob's amplitude as its length.
  The binder already holds its fills to this; a chained law is held to it by the binder.
  A change of a stated value ("a gas at 27 °C is heated by 100 °C") is no end of it: read
  as the final temperature it gave 124 kPa for 133 (review 2026-11-13);
- a value the words put where the body gets to, filling where it starts: "how long to first
  reach a height of 15 m" was a launch from 15 m, 4.72 s for 0.99 s (audit 2026-11-07);
- air resistance said to act on a motion under gravity, whose laws leave it out: "dropped
  from 20 m and air resistance is significant" was 19.8 m/s, verified;
- a speed said to be constant answered by a law of a changing speed: "a constant speed of
  20 m/s for 5 s and covers 200 m" was 60 m/s, verified;
- a wave's speed for an ask about a particle of the medium, whose speed needs the
  amplitude;
- a diverging lens's law for a lens not called diverging, or an ask that is not its own
  ("the power of the lens" was 16.7 cm, review 2026-11-13);
- a law of one place of a vertical circle, in a question that names another place and
  never says the speed is steady: the speed is the other place's (``place_laws``);
- a clause that scales a stated value: "amplitude 0.1 m and period 2 s. If the amplitude is
  doubled, what is its maximum speed?" answered for 0.1 m, 0.314 m/s for 0.628;
- a straight-line law of a force's work for a turn, or with an angle measured from another
  line than the motion (``work_geometry``): half a turn of a spanner was 135 J for 424 J;
- a change of height energy (mgh, the work against or by gravity) for a body moved only
  along the level: "moved horizontally across the lower deck. The deck is 5 m below the
  bridge. The change in gravitational potential energy?" was 147.15 J, verified, for 0 J
  (QA, 2026-12-17): the 5 m is where it is, never how far it rose;
- a law of constant acceleration where the question says the acceleration may not be
  constant: "reaches 9 m/s after 3 s. I don't know whether the acceleration was constant.
  Can you determine the distance uniquely?" was 13.50 m, verified, for "no" (QA,
  2026-12-17).
"""

from __future__ import annotations

import re

from app.modules.physics.ask import ask_clause
from app.modules.physics.catalog.lens import DIVERGING_LENS_LAWS
from app.modules.physics.decay_share import ASKED_GONE_MARKER, asked_share
from app.modules.physics.extractors.kinematics import gravity_moves_it
from app.modules.physics.givens import PHYSICS_UNITS
from app.modules.physics.motion import read_motion
from app.modules.physics.place_laws import names_another_place
from app.modules.physics.release import fall_disturbed, falls_at_g
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.solvers.si import params_in_si
from app.modules.physics.vertical_work import (
    travels_vertically,
    vertical_work_unread,
)
from app.modules.physics.work_direction import conflicting_work_direction
from app.modules.physics.work_geometry import (
    angle_from_another_line,
    force_work_law,
    moves_along_the_level,
    states_a_turn,
)
from app.services.law_binding.domains import outside_domain
from app.services.law_binding.fit import (
    given_kind,
    given_labels,
    read_givens,
    value_end,
    variable_kind,
)
from app.services.law_binding.labels import holds
from app.services.law_binding.roles import variable_role
from app.services.law_binding.spec import FormulaSpec, result_variable, variable_for
from app.services.law_binding.words import words_before
from app.services.solving import SolveServiceError
from app.services.stem.scaled_followup import scaled_given

# Where the body gets to: "first reach a height of 15 m", "rises to 20 m", "climbs to".
_REACHED = re.compile(
    r"\b(?:reach(?:es|ed|ing)?|(?:rises?|rose|climbs?|climbed|gets?|goes|went)\s+(?:up\s+)?to)"
    r"\s+(?:(?:a|an|the)\s+)?(?:(?:height|altitude|level|point)\s+(?:of\s+)?)?$"
)
# Laws of a motion under gravity alone.
_MOTION_KINDS = frozenset({"kinematics", "projectile", "suvat", "energy"})
_HOLDS_ITS_SPEED = re.compile(
    r"\b(?:constant|steady|uniform|unchanging|unchanged)\s+(?:speed|velocity)\b"
)

# The question doubts the constant acceleration its law needs: "I don't know whether the
# acceleration was constant", "the acceleration is not necessarily uniform", "a varying
# acceleration", "not uniformly accelerated". "Assuming the acceleration is constant" keeps it.
# "\b" first: a contraction is read from its word's start, never from each of its letters.
# Only a denial doubts constancy ("not constant", "never uniform", "no longer steady"): a value
# not known ("its acceleration is unknown but constant") is still constant.
_DOUBT = r"(?:\b[\w']*n't|\bnot|\bnever|\bno\s+longer)"
# A word between a doubt and the acceleration it doubts: never a clause break or another
# quantity's word ("its velocity is not constant but its acceleration is constant"), and never
# "and", which starts another statement ("friction is not present and the acceleration is
# constant").
_DOUBTED_GAP = (
    r"(?:(?!(?:and|but|because|while|whereas|although|though|yet|so|velocity|speed|constant"
    r"|uniform|steady)\b)[\w']+\s+)"
)
_STEADY_WORD = r"(?:constant|uniform|steady)\b"
_ACCELERATION_IN_DOUBT = re.compile(
    r"\b(?:non[-\s]?(?:uniform|constant|steady)|varying|variable|changing|uneven|irregular)"
    r"\s+acceleration\b"
    rf"|\bacceleration\s+(?:[\w']+\s+){{0,3}}?{_DOUBT}\s+{_DOUBTED_GAP}{{0,2}}?{_STEADY_WORD}"
    rf"|{_DOUBT}\s+{_DOUBTED_GAP}{{0,4}}?acceleration\s+(?:[\w']+\s+){{0,2}}?{_STEADY_WORD}"
    r"|\b(?:not|never)\s+(?:[\w']+\s+)?(?:uniformly|steadily|constantly)\s+accelerat"
    r"|\baccelerat\w*\s+non[-\s]?uniformly\b"
    r"|\bacceleration\s+(?:varies|varied|changes|changed|(?:is|was)\s+changing)\b"
)
# The laws of a change of height: mgh, and the work against or by gravity.
_HEIGHT_CHANGE_LAWS = frozenset({"potential_energy", "work_against_gravity"})
# An ask of a change: "the change in", "gains", "loses", "ΔU". A potential energy asked as it
# stands ("what is its potential energy?") is the height's, wherever the body moved.
_ASKS_A_CHANGE = re.compile(
    r"\b(?:chang\w*|gain\w*|los(?:e|es|t|ing)|increas\w*|decreas\w*)\b|Δ|\\Delta"
)


def _no_height_change(spec: FormulaSpec, text: str) -> bool:
    """The height energy's change is not mgh as stated: the body is moved only along the
    level, and the ask is a change (the work against or by gravity always is one, a potential
    energy when asked as a change). A signed change for a body that ends lower is the law's
    own negative variant (``vertical_work.signed_height_change``)."""
    if not moves_along_the_level(text) or travels_vertically(text):
        return False
    return (
        spec.id != "potential_energy" or _ASKS_A_CHANGE.search(ask_clause(text) or "") is not None
    )


_EXPLICIT_AXIS_SIGN = re.compile(r"\b(?:positive|negative)\b")
_VELOCITY = re.compile(r"\bvelocity\b")
_MAGNITUDE = re.compile(r"\bmagnitudes?\b")


def _needs_signed_displacement(text: str) -> bool:
    clause = (ask_clause(text) or "").lower()
    return (
        _VELOCITY.search(clause) is not None
        and _MAGNITUDE.search(clause) is None
        and _EXPLICIT_AXIS_SIGN.search(text.lower()) is not None
    )


def refuses(spec: FormulaSpec, intent: PhysicsIntent, text: str, *, chained: bool) -> bool:
    """``spec`` filled as ``intent`` does not describe the question ``text``."""
    lower = text.lower()
    return (
        _outside_its_domain(spec, intent)
        or (spec.id == "kinetic_energy_after_net_force" and _unread_force_interval(lower))
        or (spec.id == "closed_path_average_velocity" and _asks_about_subinterval(text))
        or (spec.id in {"average_speed", "rate_speed"} and _needs_signed_displacement(text))
        or (not chained and _names_another_quantity(spec, intent, text))
        or _starts_where_it_gets_to(spec, intent, text)
        or _disturbed_fall(spec, intent, text)
        or (spec.id == "suvat_velocity" and _names_one_of_two_visits(intent, lower))
        or (spec.kind == "suvat" and holds_its_speed(lower))
        or (spec.kind == "suvat" and _ACCELERATION_IN_DOUBT.search(lower) is not None)
        or (spec.id in _HEIGHT_CHANGE_LAWS and _no_height_change(spec, text))
        or (names_another_place(spec, lower) and not holds_its_speed(lower))
        or (_gives_what_is_left(spec) and asked_share(text) in ("gone", "unsaid"))
        or _scales_a_given(lower)
        or (_a_wave_speed(spec) and _asks_of_the_medium(text))
        or (spec.id in DIVERGING_LENS_LAWS and spec.id not in diverging_lens_asks_of(text))
        or (force_work_law(spec) and _straight_line_misread(intent, text))
        or (spec.id == "work_against_gravity" and vertical_work_unread(text))
    )


_ONE_VISIT = re.compile(
    r"\b(?:outward|outbound|first|second\s+time|return(?:ing|s)?|way\s+(?:out|up|back|down))\b"
)


def _names_one_of_two_visits(intent: PhysicsIntent, lower: str) -> bool:
    """A body slowed to a turn is twice at one displacement, and no law here holds which visit
    is asked: "its velocity at 16 m on the outward leg" was both 6 and -6 m/s."""
    p = params_in_si(intent)
    return (
        not p.get("distance_path", 1.0)
        and "t" not in p
        and p.get("u", 0.0) * p.get("a", 0.0) < 0
        and _ONE_VISIT.search(lower) is not None
    )


def _asks_about_subinterval(text: str) -> bool:
    clause = ask_clause(text) or ""
    whole = re.sub(
        r"\b(?:during|over|for)\s+(?:the\s+)?(?:whole|entire|full|complete)\s+"
        r"(?:lap|trip|journey|interval)\b",
        "",
        clause,
        flags=re.I,
    )
    return (
        re.search(
            r"\b(?:first|last|half|quarter|midway|between|until|before|during|over|after)\b",
            whole,
            re.I,
        )
        is not None
    )


def _unread_force_interval(lower: str) -> bool:
    from app.modules.physics.net_force import states_net_force

    motion = read_motion(lower)
    return (
        not states_net_force(lower)
        or not motion.starts_at_rest
        or motion.ends_at_rest
        or re.search(
            r"\b(?:varies|varying|variable|non[ -]?constant|then|another|rotat\w*|"
            r"increas\w*|decreas\w*|chang(?:es|ed|ing)|doubles?|halves?|ramps?|"
            r"linearly|time[ -]dependent|oscillat\w*)\b",
            lower,
        )
        is not None
    )


def _straight_line_misread(intent: PhysicsIntent, text: str) -> bool:
    """A force's straight-line work for a turn, or its cos θ for an angle from another line
    than the motion (``work_geometry``)."""
    angled = "angle" in (intent.physics_params or {})
    return (
        conflicting_work_direction(text)
        or states_a_turn(text)
        or (angled and angle_from_another_line(text))
    )


# The ask names a part of the medium, whose speed is no wave's: "the maximum speed of a
# particle", "how fast does a point on the string move". A wave moves at one steady speed,
# so a maximum speed is a particle's too.
_PART_OF_THE_MEDIUM = re.compile(
    r"\b(?:particles?|points?|elements?|segments?)\b"
    r"|\b(?:max(?:imum)?|peak|greatest|top|highest)\s+(?:speed|velocity)\b"
)


def _a_wave_speed(spec: FormulaSpec) -> bool:
    return spec.kind == "waves" and spec.result_symbol == "v"


def _asks_of_the_medium(text: str) -> bool:
    """The ask is the speed of the medium's own motion: a wave law answered it with the wave's
    speed, 4 m/s for a particle whose speed needs the amplitude (review 2026-11-13)."""
    clause = ask_clause(text)
    return clause is not None and _PART_OF_THE_MEDIUM.search(clause.lower()) is not None


# A clause of the question on its own: "If the amplitude is doubled, what is ...".
_CLAUSES = re.compile(r"[^,.;:?!]+")


def _scales_a_given(lower: str) -> bool:
    """A clause scales a stated value ("if the amplitude is doubled"): the law filled with the
    value as stated answers the question before the change (``scaled_followup``)."""
    return any(
        scaled_given(clause.group().strip()) is not None for clause in _CLAUSES.finditer(lower)
    )


def diverging_lens_asks_of(text: str) -> frozenset[str]:
    """The diverging-lens laws the question asks: its lens diverges and its ask is one of
    the laws' (``extractors/optics_laws``)."""
    from app.modules.physics.extractors.optics_laws import diverging_lens_asks
    from app.modules.physics.optic_elements import diverging_lens

    return diverging_lens_asks(text) if diverging_lens(text) else frozenset()


def _gives_what_is_left(spec: FormulaSpec) -> bool:
    """A law of what a decaying sample has left, which an ask of what went rules out."""
    return spec.binding is not None and ASKED_GONE_MARKER in spec.binding.excludes


def _outside_its_domain(spec: FormulaSpec, intent: PhysicsIntent) -> bool:
    try:
        values = params_in_si(intent)
    except SolveServiceError:
        # A unit the solver cannot read is the solver's to refuse.
        return False
    return outside_domain(spec, values) is not None


def _names_another_quantity(spec: FormulaSpec, intent: PhysicsIntent, text: str) -> bool:
    """A named value is read as another quantity: no input of its kind can take it, or the
    input that took it cannot. "A rod heated from 20 °C through 50 °C" took the change as the
    final temperature, ΔT = 30 K for 50 (review 2026-11-13)."""
    givens = read_givens(text, PHYSICS_UNITS)
    stated = result_variable(spec)
    inputs = [v for v in (*spec.variables, *((stated,) if stated else ())) if v.visible]
    filled = intent.physics_params or {}
    for given, label in zip(givens, given_labels(text.lower(), givens), strict=True):
        if label is None:
            continue
        kind = given_kind(given, PHYSICS_UNITS)
        alike = [variable for variable in inputs if variable_kind(variable) == kind]
        took = [variable for variable in alike if filled.get(variable.name) == given.value]
        if (alike and not any(holds(variable, label) for variable in alike)) or (
            took and not any(holds(variable, label) for variable in took)
        ):
            return True
    return False


def _starts_where_it_gets_to(spec: FormulaSpec, intent: PhysicsIntent, text: str) -> bool:
    """An input at the start (h₀, v₀, u: ``roles``) holds a value said as where it gets to."""
    starts = {
        value
        for name, value in (intent.physics_params or {}).items()
        if (variable := variable_for(spec, name)) is not None
        and variable_role(variable) == "initial"
    }
    lower = text.lower()
    previous = 0
    for given in read_givens(text, PHYSICS_UNITS):
        if given.value in starts and _REACHED.search(words_before(lower, previous, given.start)):
            return True
        previous = value_end(lower, given)
    return False


# The laws that place a body in space and time (a fall's time, a height reached, a distance):
# a slope it moves along, or a carrier it leaves, changes them; its energy alone (mgh) never.
_WHERE_AND_WHEN = frozenset({"kinematics", "projectile", "suvat"})


def _disturbed_fall(spec: FormulaSpec, intent: PhysicsIntent, text: str) -> bool:
    """A law of a fall at g, when something but gravity acts on it or carries the body as it
    leaves (``release.fall_disturbed``, the reader the drawn drop shares): "a skydiver with a
    parachute" fell 44.1 m freely. A reading that launched the body at its carrier's speed
    ("a balloon rising at 5 m/s", "a plane flying horizontally at 200 m/s") read the carrier."""
    params = intent.physics_params or {}
    acceleration = params.get("a")
    # A suvat reading at about 9.8 m/s² is a fall only when gravity moves the body: "a car
    # accelerates at 9.8 m/s² along a horizontal track" falls nowhere (review of #3114).
    at_g = (spec.kind in _MOTION_KINDS and _uses_gravity(spec)) or (
        spec.kind == "suvat"
        and acceleration is not None
        and falls_at_g(acceleration, text)
        and gravity_moves_it(text.lower())
    )
    if not at_g:
        return False
    launched = any(params.get(name) for name in ("v0", "u", "angle"))
    moving = spec.kind in _WHERE_AND_WHEN
    return fall_disturbed(
        text,
        launched=launched,
        moving=moving,
        speeds=moving
        or spec.result_symbol in _SPEEDS
        or any(variable.name in _SPEEDS for variable in spec.variables),
        g=params.get("g") or (abs(acceleration) if acceleration else None),
    )


# The result or variables of a law of a falling body's speed (drop_speed, a pendulum's),
# which drag changes; a law of its energy at a height (mgh, lifting power) has none.
_SPEEDS = frozenset({"v", "v1", "v2", "u", "v0"})


def _uses_gravity(spec: FormulaSpec) -> bool:
    return any(variable.name == "g" for variable in spec.variables)


def holds_its_speed(lower: str) -> bool:
    """The question says the speed is constant and says nothing that changes it."""
    return _HOLDS_ITS_SPEED.search(lower) is not None and not read_motion(lower).changes_speed
