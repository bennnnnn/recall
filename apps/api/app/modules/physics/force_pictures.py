"""Draw the forces on a body: its free-body diagram, with numbers or none.

"Draw the forces on a box sliding down a 30° incline with friction" names no mass
and no μ, so no law solves it and no solver drew its picture; the model drew ASCII
art in a text block instead. The picture needs only the situation: the body, what
it rests on or hangs from, and what pulls or pushes it. Its arrows keep symbol
labels (mg, N, f, T); an angle the user gave is drawn as given, and none is
invented ("θ" when they named none).

A block pushed or pulled along a slope, or sliding up one, gets the push or the
rope and friction against the motion. Pulleys and bodies going round are
``force_rigs.py``'s. A situation neither knows (two ropes, a spring, an orbit)
draws nothing, and the model answers in words.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.modules.physics.extractors.cues import no_friction_acts
from app.modules.physics.force_joined import joined_blocks
from app.modules.physics.force_rigs import ANGLE, ROUND_BODY, SLOPE, listed, rig_picture
from app.modules.physics.schemas import (
    SimulationAngle,
    SimulationBlockSpec,
    SimulationBody,
    SimulationVector,
)
from app.modules.physics.solvers.force_scenes import free_body_scene
from app.modules.physics.solvers.friction import incline_scene
from app.services.solving import VerifiedPhysicsBlock

# Asked to see the forces: "draw the forces on", "free-body diagram", "what forces act".
_ASKS = re.compile(
    r"\bfree[\s-]?body\b|\bfbds?\b|\bforce\s+diagram\b"
    r"|\b(?:draw|sketch|show|label|illustrate|mark|diagram)\b[^.?!\n]{0,40}?\bforces?\b"
    r"|\bwhat\s+(?:are\s+the\s+)?forces\b|\bforces?\s+(?:acting|that\s+acts?|which\s+acts?)\b",
    re.IGNORECASE,
)
# The one vocabulary of vehicles: the body reader and the vehicle reader both take it, one
# or many ("a van", "two buses"), so a vehicle is never drawn as a box on a surface with its
# driving force and resistance left out (review of #2603).
_VEHICLE_WORDS = (
    r"car|bus|truck|lorry|van|bike|bicycle|cyclist|motorcycle|motorbike|scooter|vehicle|tractor"
)
_PLURAL = r"(?:e?s)?"
# The thing the forces act on. "The forces of the market" names none, and the "body" of a
# "free body diagram" is no body.
_BODY = re.compile(
    r"\b(?:box|block|crate|mass|object|cart|sled|sledge|ball|book|brick|skier|person|"
    r"man|woman|child|kid|load|weight|package|parcel|trolley|wagon|cylinder|(?<!free\s)"
    r"(?<!free-)body|bob|lamp|sign|picture|chandelier|bucket|stone|rock|apple|puck|suitcase|"
    rf"chair|bag|toy|{_VEHICLE_WORDS}){_PLURAL}\b",
    re.IGNORECASE,
)
# A body that rolls on a surface rather than slides.
_ROLLS = re.compile(r"\b(?:cylinder|ball|wheel|sphere|disc|disk|hoop|roller|marble)", re.I)
# A body that rolls, which on a rough surface needs friction this picture does not place.
_ROLLING = re.compile(r"\broll(?:s|ed|ing)?\b", re.I)
# Several free-body diagrams asked for ("at the start, during and at the end of its fall"):
# this file draws one, which would say only part of it.
_SEVERAL = re.compile(r"\b(?:free[\s-]?body|force)\s+diagrams\b|\bfbds\b", re.IGNORECASE)
# What "forces ... on" names when it is no body this file draws: a ladder against a wall, a
# beam, a bridge. A pronoun points back to the body named before it, and so do "each" and
# "both" standing alone ("the forces on each and graph ..."), never before a noun ("both ends
# of the ladder", "each wheel").
_POINTS_BACK = re.compile(
    r"\s*(?:it|them|this|that|him|her)\b"
    r"|\s*(?:each|both)\b(?=\s*(?:[.,;:?!]|$|(?:and|or|of\s+(?:them|these|those))\b))",
    re.IGNORECASE,
)
# The noun phrase straight after "on": up to "of", "with", "that", "which", a comma or a stop.
_NOUN_PHRASE = re.compile(
    r"[^.,;:?!]{0,40}?(?=\s+(?:of|with|that|which|who|resting|leaning|against|on|in|at|if"
    r"|when|as|and)\b|[.,;:?!]|$)",
    re.IGNORECASE,
)
_HANGING = re.compile(
    r"\b(?:hang(?:s|ing)?|hung|suspended|dangl(?:es|ing))\b"
    r"|\bfrom\s+(?:a|the)\s+(?:ceiling|rope|string|cable|hook|chain|thread|beam)\b",
    re.IGNORECASE,
)
_FALLING = re.compile(
    r"\b(?:falling|falls|dropped|free[\s-]?fall|thrown|tossed|projectile)\b"
    r"|\b(?:in|through)\s+the\s+air\b|\bmid-?air\b|\bin\s+flight\b",
    re.IGNORECASE,
)
# The top of a path is flight only for a body nothing holds: a pendulum bob or a swing at the
# top of its arc is still on its string (review of #3028).
_TOP_OF_FLIGHT = re.compile(r"\btop\s+of\s+(?:its|the)\s+(?:path|flight|trajectory|arc)\b", re.I)
# A projectile launched at an angle is a body in the air too: "a ball is kicked at 20 m/s at
# 30 degrees ... draw the forces on the ball at the top" drew nothing (QA chat, 2026-12-12).
# The gap may hold a decimal speed ("20.5 m/s"). Never one on a surface ("struck by the cue at
# 30° on a table", "hit at 30° across the ice", "kicked across the floor") nor one held by a
# string or a swing, whose top is no flight; nor a gun or a cannon that fires, whose recoil
# question asks about the body that fires (review of #3028).
_LAUNCHED = re.compile(
    r"\b(?:kick|launch|lob|hurl|throw|threw|project)\w*\b(?:[^.]|\.\d){0,40}?"
    r"\bat\s+(?:an\s+angle|\d+(?:\.\d+)?\s*(?:°|\u00ba|deg(?:rees?)?))",
    re.IGNORECASE,
)
_HELD_OR_ON_A_SURFACE = re.compile(
    r"\b(?:across|along|slides?|sliding|rolls?|rolling|pendulum|swing|bob|string|rope)\b"
    r"|\bon\s+(?:a|the)\s+(?:table|floor|ice|surface|road|desk|track|ground)\b",
    re.IGNORECASE,
)


# Where a projectile starts, which names a surface without putting the body on it.
# "from level ground", "off a table top", "hits the ground 60 m away", "lands on the floor".
_LAUNCH_SPOT = re.compile(
    r"\b(?:from|off)\s+(?:a\s+|the\s+)?(?:(?:level|horizontal|flat)\s+)?"
    r"(?:ground|floor|table(?:\s*top)?|desk|cliff|roof)\b|\bground\s+level\b"
    r"|\b(?:hits?|lands?|strikes?|reach(?:es)?)\s+(?:on\s+)?(?:the\s+)?(?:(?:level|horizontal)\s+)?"
    r"(?:ground|floor)\b",
    re.IGNORECASE,
)


def _launched_into_the_air(text: str) -> bool:
    """Launched at an angle, and nothing puts the body on a surface ("on a smooth table",
    "on frictionless ice") or on a string; an impact ("hits the floor at 30°") is no launch
    (review of #3028)."""
    launched = _LAUNCHED.search(text) is not None or _TOP_OF_FLIGHT.search(text) is not None
    if not launched or _HELD_OR_ON_A_SURFACE.search(text) is not None:
        return False
    return _SURFACE.search(_LAUNCH_SPOT.sub(" ", text)) is None


_SURFACE = re.compile(
    r"\b(?:table|floor|ground|desk|surface|road|ice|counter|shelf)\b", re.IGNORECASE
)
_PULLED = re.compile(r"\b(?:pull(?:s|ed|ing)?|tow(?:s|ed|ing)?|drag(?:s|ged|ging)?)\b", re.I)
_PUSHED = re.compile(r"\bpush(?:es|ed|ing)?\b|\bshov(?:e|es|ed|ing)\b", re.IGNORECASE)
_FRICTION = re.compile(r"\b(?:friction|rough|kinetic|static|coefficient)\b|μ", re.IGNORECASE)
# A body pushed, pulled or sliding on a real surface rubs against it: "A book is placed
# on a table and pushed" and "a body sliding on an inclined plane" had no friction drawn
# (2026-10-30, a Class 8 book, whose chapter on friction draws it). Only "smooth",
# "frictionless" and the like leave it out, and a body at rest with nothing pushing it
# has none ("lies on the floor, not moving", "resting on the floor of a moving lift").
_DRIVEN = re.compile(
    r"\b(?:push(?:es|ed|ing)?|pull(?:s|ed|ing)?|drag(?:s|ged|ging)?|tow(?:s|ed|ing)?"
    r"|shov(?:e|es|ed|ing))\b",
    re.IGNORECASE,
)
# "A moving bus" or "a moving lift" names how the vehicle goes, not the body sliding.
_SLIDING = re.compile(
    r"\b(?:slid(?:e|es|ing)|mov(?:es|ed)|moving(?!\s+(?:bus|car|train|truck|lift|elevator"
    r"|vehicle|walkway|belt|platform|escalator)))\b",
    re.IGNORECASE,
)
# A vehicle stands on a road: "the forces acting on a car" names no surface.
_VEHICLE = re.compile(rf"\b(?:{_VEHICLE_WORDS}){_PLURAL}\b", re.IGNORECASE)
# A part of the vehicle ("a car engine piston", "a bicycle chain"), someone riding in it
# ("a person standing in a moving bus") or a hill: not the vehicle on a level road.
_VEHICLES = rf"(?:(?:{_VEHICLE_WORDS}|train){_PLURAL})"
_RIDERS = (
    r"(?:person|man|woman|child|boy|girl|passenger|driver|people|box|block|crate|book|bag"
    r"|ball|suitcase|package|parcel|load)"
)
_NOT_THE_VEHICLE = re.compile(
    rf"\b{_VEHICLES}(?:'s)?\s+(?:engine|piston|tyres?|tires?|wheels?|chain|seat|door|battery"
    r"|axle|pedals?)\b"
    rf"|\b{_RIDERS}\b[^.?!]*\b(?:in|on|of|inside)\s+(?:a|the)\s+(?:moving\s+)?{_VEHICLES}\b"
    r"|\b(?:hill|slope|ramp|incline)\b",
    re.IGNORECASE,
)
# "Draw the forces on the car", "forces acting on a parked car": the body is named after.
_FORCES_ON = re.compile(r"\bforces?\b[^.?!]{0,30}?\bon\b", re.IGNORECASE)
# Pulled by another: a rope's tension, not its own engine, which this picture does not draw.
_STEADY = re.compile(r"\b(?:constant|uniform|steady)\s+(?:velocity|speed)\b", re.I)
_TOWED = re.compile(r"\b(?:towed|being\s+pulled|pulled\s+by|trailer)\b", re.IGNORECASE)
_PARKED = re.compile(r"\b(?:parked|at\s+rest|stationary|not\s+moving|standing\s+still)\b", re.I)
# No engine force forward: braking, coasting or slowing down.
_NO_DRIVE = re.compile(
    r"\b(?:brak(?:e|es|ed|ing)|coast(?:s|ed|ing)?|engine\s+off|slow(?:s|ing)\s+down"
    r"|decelerat\w*)\b",
    re.IGNORECASE,
)
_AT_REST = re.compile(
    r"\b(?:at\s+rest|rests|resting|stationary|held|not\s+moving|"
    r"(?:does\s+not|doesn'?t)\s+(?:slide|move))\b",
    re.IGNORECASE,
)
_UPHILL = re.compile(
    r"\b(?:up|upward|upwards)\s+(?:the\s+|an?\s+)?(?:incline|ramp|slope|hill)\b"
    r"|\b(?:slid(?:es|ing)?|mov(?:es|ing)|pushed|pulled|dragged)\s+up\b",
    re.IGNORECASE,
)
_ROPE = re.compile(r"\b(?:rope|string|cable|cord|chain)\b", re.IGNORECASE)
_DOWNHILL = re.compile(
    r"\b(?:push|pull|drag|tow|lower)\w*\s+(?:it\s+)?down\b"
    r"|\bdown\s+(?:the\s+|an?\s+)?(?:incline|ramp|slope|hill)\b",
    re.IGNORECASE,
)
_HORIZONTAL = re.compile(r"\bhorizontal(?:ly)?\b", re.IGNORECASE)
_RISING = re.compile(r"\b(?:thrown|tossed|launched|going|moving)\s+(?:straight\s+)?up", re.I)
_AIR = re.compile(r"\b(?:air\s+resistance|drag\s+force|air\s+friction|with\s+drag)\b", re.I)
# Air resistance the question sets aside: "ignore air resistance", "neglecting air
# resistance", "no air resistance", "without drag" (review of #3028: a kicked ball "Ignore air
# resistance" got an air-resistance arrow).
# "Do not neglect air resistance" keeps it, as the set-aside reader's guards do (set_aside).
_NO_AIR = re.compile(
    r"(?<!not\s)(?<!never\s)(?<!n't\s)(?<!without\s)"
    r"\b(?:ignor\w*|neglect\w*|no|without|disregard\w*)\s+(?:the\s+)?"
    r"(?:air\s+(?:resistance|friction)|drag)\b"
    r"|\b(?:air\s+resistance|drag)\s+(?:is\s+|can\s+be\s+)?(?:ignored|neglected|negligible)\b",
    re.I,
)
# A rope or a second body: more than one free-body picture, or one this file does not draw.
_TOO_MANY = re.compile(
    r"\b(?:two|three|both|pair\s+of)\s+(?:ropes|strings|cables|blocks|boxes|masses)\b"
    r"|\bpulley\b|\batwood\b|\bcurve\b|\bcircle\b|\bloop\b|\borbit\b|\bspring\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ForcePicture:
    """The free-body picture of a described situation and what it shows, in words."""

    spec: SimulationBlockSpec
    shows: str
    # More diagrams of the same situation, each body on its own (``force_joined``).
    also: tuple[SimulationBlockSpec, ...] = ()


def force_picture(text: str, *, asked: bool = True) -> ForcePicture | None:
    """The free-body diagram a request to see the forces on a body asks for, or None.
    ``asked``: the words must ask to see the forces; off, the turn's figure read has said
    the question's picture is its forces (``scene_drawing.forces``)."""
    if len(text) > 600 or (asked and _ASKS.search(text) is None) or _BODY.search(text) is None:
        return None
    if _on_something_else(text):
        return None
    friction = _FRICTION.search(text) is not None and not no_friction_acts(text)
    rig = rig_picture(text, friction)
    several = _SEVERAL.search(text) is not None
    # A rig of several bodies draws each with its own forces: the "free-body diagram for each
    # mass" an Atwood machine is asked for. One body asked for in several diagrams is not.
    if rig is not None and (not several or len(rig[0].bodies) > 1):
        return ForcePicture(*rig)
    # Two blocks joined by a rope on a floor, which ``_TOO_MANY`` below refuses as two
    # bodies; they rub against it unless it is smooth (``rubs`` below). ``joined_blocks``
    # refuses ``_TOO_MANY``'s other setups itself (a spring, a pulley, a second rope).
    if rig is None:
        rough = friction or not no_friction_acts(text)
        joined = joined_blocks(text, rough, hanging=_HANGING.search(text) is not None)
        if joined is not None:
            (first, *rest), shows = joined
            return ForcePicture(first, shows, tuple(rest))
    if several or rig is not None or _TOO_MANY.search(text) is not None:
        return None
    # At rest, or sliding at a constant velocity with nothing driving it: a lone friction
    # arrow would leave the picture's forces unbalanced.
    still = _AT_REST.search(text) is not None or _STEADY.search(text) is not None
    rubs = friction or (
        not no_friction_acts(text)
        and (_DRIVEN.search(text) is not None or (_SLIDING.search(text) is not None and not still))
    )
    if _VEHICLE.fullmatch(_subject(text)) is not None:
        return _vehicle(text)
    if SLOPE.search(text) is not None:
        return _on_incline(text, rubs)
    if _HANGING.search(text) is not None:
        return _hanging()
    if _FALLING.search(text) is not None or _launched_into_the_air(text):
        return _in_the_air(text)
    if _SURFACE.search(text) is not None:
        # A round body pulled or pushed (a cylinder pulled by a string off its top), or rolling
        # on a rough surface, is no box sliding: its friction and the point the pull acts at
        # are another picture. One at rest or moving freely ("a ball moves along a smooth
        # table at constant speed") is weight and normal, as drawn (review of #2603).
        moving = _DRIVEN.search(text) is not None or (
            _ROLLING.search(text) is not None and friction
        )
        if _ROLLS.search(_subject(text)) is not None and moving:
            return None
        return _on_surface(text, rubs)
    return None


def _on_something_else(text: str) -> bool:
    """ "the forces that act on the ladder": the forces are named on a thing that is no body
    this file draws, so a box drawn for the ladder's "mass" would be another picture (a
    ladder against a wall was drawn as a box on level ground, textbook round 2026-11-25)."""
    asked = _FORCES_ON.search(text)
    if asked is None or _POINTS_BACK.match(text, asked.end()) is not None:
        return False
    # "the forces when a block rests on a table": the body is named before the "on".
    if _BODY.search(asked.group(0)) is not None:
        return False
    # Only the thing straight after "on": "a uniform ladder of mass 20 kg" is a ladder, its
    # "mass" no body of its own (review of #2603, round 2).
    named = _NOUN_PHRASE.match(text, asked.end())
    phrase = named.group(0) if named else text[asked.end() : asked.end() + 40]
    return _BODY.search(phrase) is None


def _subject(text: str) -> str:
    """The body whose forces are asked for: the one just after "forces on", else the
    first one named ("A lamp hangs from the ceiling of a bus" is the lamp's)."""
    asked = _FORCES_ON.search(text)
    body = _BODY.search(text, asked.end(), asked.end() + 40) if asked else None
    body = body or _BODY.search(text)
    return body.group(0).lower() if body else ""


def _angle(text: str) -> float | None:
    match = ANGLE.search(text)
    if match is None:
        return None
    deg = float(match[1])
    return deg if 0 < deg < 90 else None


def _on_incline(text: str, friction: bool) -> ForcePicture | None:
    deg = _angle(text)
    held = _AT_REST.search(text) is not None
    push = _PUSHED.search(text) is not None
    rope = not push and (_PULLED.search(text) is not None or _ROPE.search(text) is not None)
    if push or rope or _UPHILL.search(text) is not None:
        return _driven_on_incline(text, deg, friction, held=held, push=push, rope=rope)
    specs = incline_scene(deg or 30.0, mu=1.0 if friction else 0.0, held=held)
    if not specs:
        return None
    shown = f"{deg:g}°" if deg else "θ"
    forces = ["its weight mg", "the normal force N"]
    if friction or held:
        forces.append("friction f up the slope")
    spec = specs[0]
    angles = [angle.model_copy(update={"label": shown}) for angle in spec.angles]
    shows = f"a block on a {shown} slope with " + listed(forces)
    alt = f"A block on a {shown} slope: " + listed(forces) + "."
    return ForcePicture(spec.model_copy(update={"angles": angles, "alt": alt}), shows)


def _driven_on_incline(
    text: str, deg: float | None, friction: bool, *, held: bool, push: bool, rope: bool
) -> ForcePicture | None:
    """A push or a rope along the slope, or a block sliding up it: friction opposes the
    motion. Held still by the push or the rope, friction takes whichever way keeps the
    block from sliding, so it is named in words and not drawn."""
    down = (push or rope) and _DOWNHILL.search(text) is not None
    moving_up = not held and not down
    specs = incline_scene(deg or 30.0, mu=1.0 if friction and down and not held else 0.0)
    if not specs:
        return None
    spec = specs[0]
    theta = math.radians(deg or 30.0)
    # The slope falls to the right: down it is (cos θ, -sin θ), its surface normal (sin θ, cos θ).
    along = (math.cos(theta), -math.sin(theta)) if down else (-math.cos(theta), math.sin(theta))
    shown = f"{deg:g}°" if deg else "θ"
    forces = ["its weight mg", "the normal force N"]
    vectors: list[SimulationVector] = []
    if push or rope:
        name = "F" if push else "T"
        flat = push and _HORIZONTAL.search(text) is not None
        dx, dy = ((1.0 if down else -1.0), 0.0) if flat else along
        vectors.append(SimulationVector(anchor=[0.0, 0.0], dx=dx, dy=dy, label=name, body=0))
        way = "horizontal" if flat else f"{'down' if down else 'up'} the slope"
        forces.append(f"the {'push' if push else 'rope tension'} {name}, {way}")
    if friction and moving_up:
        lift = spec.bodies[0].radius * 0.6
        vectors.append(
            SimulationVector(
                anchor=[-lift * math.sin(theta), -lift * math.cos(theta)],
                dx=0.6 * math.cos(theta),
                dy=-0.6 * math.sin(theta),
                label="f",
                body=0,
            )
        )
        forces.append("friction f down the slope, against the motion")
    elif friction and down and not held:
        forces.append("friction f up the slope, against the motion")
    shows = f"a block on a {shown} slope with " + listed(forces)
    if friction and held:
        shows += " (friction acts along the slope, whichever way keeps the block still)"
    angles = [angle.model_copy(update={"label": shown}) for angle in spec.angles]
    alt = f"A block on a {shown} slope: " + listed(forces) + "."
    update = {"angles": angles, "alt": alt, "vectors": vectors}
    return ForcePicture(spec.model_copy(update=update), shows)


def _hanging() -> ForcePicture:
    vectors = [
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=1.0, label="T", body=0),
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=-1.0, label="mg", body=0),
    ]
    forces = ["the tension T up the rope", "its weight mg down"]
    spec = free_body_scene(vectors, shape="box", alt="A hanging mass: " + listed(forces) + ".")
    return ForcePicture(spec[0], "a hanging mass with " + listed(forces))


def _in_the_air(text: str) -> ForcePicture:
    vectors = [SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=-1.0, label="mg", body=0)]
    forces = ["its weight mg down"]
    if _AIR.search(text) is not None and _NO_AIR.search(text) is None:
        # Drag opposes the motion: down while it rises, up while it falls.
        rising = _RISING.search(text) is not None
        vectors.append(
            SimulationVector(
                anchor=[0.0, 0.0], dx=0.0, dy=-0.4 if rising else 0.4, label="drag", body=0
            )
        )
        forces.append(f"air resistance {'down' if rising else 'up'}")
    shape = "circle" if ROUND_BODY.search(text) else "box"
    alt = "A body in the air: " + listed(forces) + "."
    spec = free_body_scene(vectors, shape=shape, alt=alt)
    return ForcePicture(spec[0], "a body in the air with " + listed(forces))


def _on_surface(text: str, friction: bool) -> ForcePicture:
    """A box on a level floor: weight and normal, then the pull or push, then friction."""
    size = 0.5
    pulled = _PULLED.search(text) is not None
    pushed = not pulled and _PUSHED.search(text) is not None
    deg = _angle(text) if pulled or pushed else None
    lift = math.sin(math.radians(deg)) * 0.7 if deg else 0.0
    vectors = [
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=-1.0, label="mg", body=0),
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=1.0 - lift, label="N", body=0),
    ]
    forces = ["its weight mg", "the normal force N"]
    angles: list[SimulationAngle] = []
    if pulled or pushed:
        name = "T" if pulled else "F"
        rad = math.radians(deg or 0.0)
        vectors.append(
            SimulationVector(
                anchor=[size, 0.0],
                dx=0.7 * math.cos(rad),
                dy=0.7 * math.sin(rad),
                label=name,
                body=0,
            )
        )
        forces.append(f"the {'pull' if pulled else 'push'} {name}")
        if deg:
            angles.append(
                SimulationAngle(vertex=[size, size], start_deg=0.0, end_deg=deg, label=f"{deg:g}°")
            )
    if friction and (pulled or pushed or _SLIDING.search(text) is not None):
        vectors.append(
            SimulationVector(anchor=[-size, -size * 0.6], dx=-0.5, dy=0.0, label="f", body=0)
        )
        forces.append("friction f against the motion")
    # The body named, drawn as a box: "a man on a level surface", not "a box".
    body = _BODY.search(text)
    noun = body.group(0).lower() if body else "box"
    article = "an" if noun[0] in "aeiou" else "a"
    alt = f"{article.capitalize()} {noun} on a level surface: " + listed(forces) + "."
    spec = _level_scene(vectors, angles, alt)
    return ForcePicture(spec, f"{article} {noun} on a level surface with " + listed(forces))


def _vehicle(text: str) -> ForcePicture | None:
    """A vehicle on a level road: weight and normal, and while it drives, the engine's
    forward force and the friction and air resistance against it."""
    vectors = [
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=-1.0, label="mg", body=0),
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=1.0, label="N", body=0),
    ]
    if _NOT_THE_VEHICLE.search(text) is not None or _TOWED.search(text) is not None:
        return None
    forces = ["its weight mg", "the normal force N from the road"]
    if _PARKED.search(text) is None and _AT_REST.search(text) is None:
        # Braking or coasting: nothing drives it, and the resistance slows it.
        if _NO_DRIVE.search(text) is None:
            vectors.append(SimulationVector(anchor=[0.5, 0.0], dx=0.7, dy=0.0, label="F", body=0))
            forces.append("the driving force F forward")
        vectors.append(SimulationVector(anchor=[-0.5, -0.3], dx=-0.5, dy=0.0, label="f", body=0))
        forces.append("friction and air resistance f backward")
    alt = "A vehicle on a level road: " + listed(forces) + "."
    spec = _level_scene(vectors, [], alt)
    return ForcePicture(spec, "a vehicle on a level road with " + listed(forces))


def _level_scene(
    vectors: list[SimulationVector], angles: list[SimulationAngle], alt: str
) -> SimulationBlockSpec:
    size = 0.5
    centre = [0.0, size]
    return SimulationBlockSpec(
        type="free_body",
        title="Free-Body Diagram",
        title_key="free_body",
        bodies=[SimulationBody(path=[centre, centre], radius=size, shape="box")],
        vectors=vectors,
        angles=angles,
        ground=True,
        x_min=-3.0,
        x_max=3.0,
        y_min=-0.5,
        y_max=3.0,
        alt=alt,
    )


def _picture_note(shows: str) -> str:
    return (
        f"Physics picture: the free-body diagram shown below the words is {shows}; call it "
        "the diagram below, never say where or how it is drawn. "
        "Do not draw it yourself: no ASCII or text-art sketch, no ```text, ```mermaid or "
        "```simulation fence for it. Name each force on the body, what exerts it and its "
        "direction, with its size in symbols (mg, N = mg cos θ, f = μN, T). Use only numbers "
        "the user gave. No Answer heading and no final value unless they asked for one and "
        "gave what it needs. Never mention a system block or that a diagram is attached."
    )


def force_picture_block(text: str) -> VerifiedPhysicsBlock | None:
    """A turn's picture with no solve behind it: the scene, and no answer or card."""
    picture = force_picture(text)
    if picture is None:
        return None
    return VerifiedPhysicsBlock(
        text=_picture_note(picture.shows),
        subject="physics",
        canonical_fence=picture.spec.model_dump(),
        canonical_fences=[spec.model_dump() for spec in picture.also],
        allow_direct=False,
    )
