"""What each scene cannot carry, read off the question: then it is not drawn.

An extra guard only: a scene is drawn from the physics reader's own reading of its setup
(``setup``), and these refuse, never accept, the phrasings a reading might still let through.

A scene draws one setup in one way: a block sliding down its slope, a projectile launched
above the horizontal, two bodies on a line moving the same way, a converging lens. The
description cannot say otherwise, so when the question's words state a
direction, an angle's reference or an apparatus the scene does not draw, beside its values
("8 m/s up a 30° incline", "30° below the horizontal", "60° to the vertical", "30° with the
surface"), nothing is drawn; a diverging lens is the lens scene's own flag, and a head-on
collision the collision scene's (``kinds``). A refusal
is always safe; a picture of the opposite motion never is.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Mapping

from app.modules.physics.catalog import formula_spec
from app.modules.physics.extractors.kinematics import gravity_moves_it
from app.modules.physics.extractors.surface_gravity import detect_gravity
from app.modules.physics.force_mentions import unexcluded_air_resistance
from app.modules.physics.motion import read_motion
from app.modules.physics.scene_drawing.values import Stated, released_from_rest
from app.services.law_binding.givens import Given
from app.services.law_binding.spec import variable_for
from app.services.law_binding.words import implied_value

Guard = Callable[[Stated, Mapping[str, Given]], bool]

_SLOPE = r"(?:incline|slope|ramp|plane|hill)"
_UP_SLOPE = re.compile(rf"\bup\b[^.;]{{0,30}}?\b{_SLOPE}\b", re.IGNORECASE)
_STATIC = re.compile(r"\bstatic\b|μ_?s\b|\bmu_?s\b", re.IGNORECASE)
_CONNECTED = re.compile(r"\b(?:pulley|string|rope|cord|hanging|connected)\b", re.IGNORECASE)
# An angle not measured up from the horizontal: below it, or from the vertical.
_NOT_ABOVE = re.compile(
    r"\bbelow\b|\bdownwards?\b|\b(?:to|from|with)\s+the\s+vertical\b|\bvertically\b",
    re.IGNORECASE,
)
# An angle measured from the surface, not from the normal.
_FROM_SURFACE = re.compile(
    r"\b(?:to|from|with|and)\s+the\s+(?:glass\s+|water\s+)?"
    r"(?:surface|boundary|interface|horizontal|face)\b|\bglancing\b|\bgrazing\b",
    re.IGNORECASE,
)
# Light coming from a medium the description gives no index for: "from water into glass".
_FROM_MEDIUM = re.compile(
    r"\bfrom\s+(?:the\s+)?(?!air\b|vacuum\b)[a-z]+\b[^;?!]{0,40}?\b(?:into|enters?|to)\b",
    re.IGNORECASE,
)
# Two moving bodies the words put on one line, the same way.
_SAME_WAY = re.compile(
    r"\bsame\s+direction\b|\bfrom\s+behind\b|\bcatch(?:es)?\s+up\b|\bovertak|\brear-?ends?\b",
    re.IGNORECASE,
)
_HEAD_ON = re.compile(
    r"\bhead[- ]on\b|\bopposite\s+directions?\b|\btowards?\s+each\s+other\b|-\s*\d", re.IGNORECASE
)
_SIDES = re.compile(r"\b(east|west|north|south|left|right)\b", re.IGNORECASE)
_DIVERGING = re.compile(r"\b(?:diverging|concave)\b", re.IGNORECASE)
_CONVERGING = re.compile(r"\b(?:converging|convex)\b", re.IGNORECASE)
_FROM = re.compile(r"\bfrom\b", re.IGNORECASE)
_INTO = re.compile(r"\b(?:into|enters?|to)\b", re.IGNORECASE)
_HANGING = re.compile(r"\b(?:hang|hangs|hanging|hung|vertical|vertically|suspended)\b", re.I)
_SPRINGS = re.compile(r"\b(?:springs|two\s+springs?|in\s+(?:series|parallel))\b", re.I)
_MIRROR = re.compile(r"\bmirrors?\b", re.IGNORECASE)
_CONCAVE_MIRROR = re.compile(
    r"\bconcave\s+(?:\w+\s+){0,2}?mirrors?\b|\bconverging\s+mirrors?\b", re.IGNORECASE
)
_OTHER_OPTICS = re.compile(r"\b(?:lens(?:es)?|convex|plane\s+mirrors?|diverging)\b", re.IGNORECASE)
_RESTING = re.compile(r"\b(?:table|incline|slope|ramp|bench|surface)\b", re.IGNORECASE)
_CIRCLE = re.compile(r"\b(?:circle|circular|conical|cone)\b", re.IGNORECASE)
_MASSIVE_PULLEY = re.compile(r"\b(?:radius|dis[ck]|inertia|cylinder|wheel)\b", re.IGNORECASE)
# A slope: "a horizontal plane" is the level table it does not mean.
_SLOPED = re.compile(r"\b(?:incline[sd]?|slopes?|ramps?|hills?)\b", re.IGNORECASE)
# A surface that rubs: friction named (never "frictionless"), "rough", "not smooth".
_RUBS = re.compile(
    r"\bfriction(?!less)|\brough\b|\bnot\s+(?:smooth|frictionless)\b|\bcoefficient\b|μ",
    re.IGNORECASE,
)


def _projectile(stated: Stated, held: Mapping[str, Given]) -> bool:
    """Launched above the horizontal: an angle below it, or from the vertical, anywhere in
    its sentence ("at an angle to the vertical of 60°") is another launch."""
    angle = held.get("angle")
    return angle is not None and _NOT_ABOVE.search(stated.sentence(angle)) is not None


# What carries the body as it is let go moves, so it leaves moving: "from a plane flying
# horizontally", "a moving train", "a rising balloon"; or it is held up as it falls (a parachute).
_VEHICLE = (
    r"(?:plane|aircraft|aeroplane|airplane|jet|helicopter|train|car|truck|lorry|bus|ship|boat"
    r"|vehicle|platform|balloon|lift|elevator)"
)
_CARRIED_OR_HELD = re.compile(
    r"\b(?:horizontal(?:ly)?|sideways|flying|cruising|in\s+flight|parachut\w*|skydiv\w*)\b"
    rf"|\b(?:moving|travell?ing|speeding|passing|rising|ascending|descending)\s+(?:\w+\s+)?"
    rf"{_VEHICLE}\b"
    rf"|\b{_VEHICLE}\s+(?:that\s+is\s+|which\s+is\s+)?"
    r"(?:moving|travell?ing|speeding|rising|ascending|descending)\b",
    re.IGNORECASE,
)
_ACCELERATION = "[length]^1 * [time]^-2"


def falls_at_g(acceleration: float, text: str) -> bool:
    """``acceleration`` is the fall's own g: the one the question states, else its body's."""
    return math.isclose(abs(acceleration), detect_gravity(text), rel_tol=0.01)


def is_vertical_release(text: str, accelerations: Iterable[float] = ()) -> bool:
    """A body released from rest that gravity alone moves straight down: nothing carries it
    sideways or holds it up (``_CARRIED_OR_HELD``), no drag, no slope, and every acceleration
    stated is the fall's g."""
    lower = text.lower()
    return (
        released_from_rest(text)
        and gravity_moves_it(lower)
        and not unexcluded_air_resistance(lower)
        and _SLOPED.search(lower) is None
        and _CARRIED_OR_HELD.search(lower) is None
        and all(falls_at_g(acceleration, text) for acceleration in accelerations)
    )


def _free_fall(stated: Stated, held: Mapping[str, Given]) -> bool:
    accelerations = [
        given.si
        for given in stated.left
        if given.dimension == _ACCELERATION and given.si is not None
    ]
    return not is_vertical_release(stated.text, accelerations)


def _incline(stated: Stated, held: Mapping[str, Given]) -> bool:
    """One block sliding down, from kinetic friction: never up, never held by static
    friction, never tied over a pulley to another."""
    text = stated.text
    return any(p.search(text) is not None for p in (_UP_SLOPE, _STATIC, _CONNECTED))


def _collision(stated: Stated, held: Mapping[str, Given]) -> bool:
    """Both on one line, the same way, the first catching the second: never head-on, never
    named opposite sides, never a second body running away from the first. A body at rest
    goes no way: "2 kg at 5 m/s hits 3 kg at rest head-on" is the first catching the second
    (physics round, 2026-12-17, T6 #3)."""
    if _HANGING.search(stated.text) is not None:
        return True  # a block hanging on a string that swings up (a pendulum)
    first, second = held.get("speed1"), held.get("speed2")
    at_rest = second is None or second.value == 0
    if not at_rest and _HEAD_ON.search(stated.text) is not None:
        return True
    if len({side.lower() for side in _SIDES.findall(stated.text)}) > 1:
        return True
    if first is None or second is None or second.value == 0:
        return False
    # Both moving: the words must say they go the same way, the first the faster.
    return _SAME_WAY.search(stated.text) is None or (first.si or 0.0) <= (second.si or 0.0)


def _from_the_surface(sentence: str) -> bool:
    """The angle is measured from the surface: as Snell's law reads it ("30 degrees to the
    plane of the block", optics' own ``from_surface``), so the two never differ, or from
    the horizontal or at a glancing angle."""
    if _FROM_SURFACE.search(sentence) is not None:
        return True
    spec = formula_spec("snell_refraction_angle")
    variable = variable_for(spec, "from_surface") if spec is not None else None
    return variable is not None and implied_value(variable, sentence.lower()) is not None


def _refraction(stated: Stated, held: Mapping[str, Given]) -> bool:
    """An angle of incidence from the normal, from the medium named first into the one
    named second; one measured from the surface, or media in an order the words do not
    say, is not drawn."""
    angle = held.get("angle")
    if angle is not None and _from_the_surface(stated.sentence(angle)):
        return True
    into, came = held.get("index"), held.get("index_from")
    if into is None:
        return False
    if came is None:
        # From air: the words name no other medium the light comes from.
        return _FROM_MEDIUM.search(stated.text) is not None
    if came.start > into.start:
        return True
    before = stated.text[max(0, came.start - 40) : came.start]
    between = stated.text[came.end : into.start]
    return _FROM.search(before) is None or _INTO.search(between) is None


def _lens(stated: Stated, held: Mapping[str, Given]) -> bool:
    """One lens, converging or diverging as the reading reads it: a mirror, or a converging
    and a diverging lens named together (two lenses), is another picture."""
    text = stated.text
    both = _DIVERGING.search(text) is not None and _CONVERGING.search(text) is not None
    return both or _MIRROR.search(text) is not None


def _concave_mirror(stated: Stated, held: Mapping[str, Given]) -> bool:
    """One concave mirror: a lens, a convex or a plane mirror is another picture."""
    text = stated.text
    return not names_concave_mirror(text)


def names_concave_mirror(text: str) -> bool:
    return _CONCAVE_MIRROR.search(text) is not None and _OTHER_OPTICS.search(text) is None


def _pendulum(stated: Stated, held: Mapping[str, Given]) -> bool:
    """A bob swinging in a plane: never one going round in a circle."""
    return _CIRCLE.search(stated.text) is not None


def _atwood(stated: Stated, held: Mapping[str, Given]) -> bool:
    """An ideal pulley with both masses hanging: one with a radius, a disk's mass or
    inertia, or a mass on a table or a slope, is another machine."""
    text = stated.text
    return _MASSIVE_PULLEY.search(text) is not None or _RESTING.search(text) is not None


def _table_pulley(stated: Stated, held: Mapping[str, Given]) -> bool:
    """A block on a smooth level table over an ideal pulley: a slope, a pulley with a radius,
    a disk's mass or inertia, or a table with friction ("rough", "not smooth") is another
    machine."""
    text = stated.text
    return any(pattern.search(text) is not None for pattern in (_MASSIVE_PULLEY, _SLOPED, _RUBS))


# Two bodies the words send toward each other.
_TOWARD = re.compile(
    r"\btowards?\s+(?:each\s+other|one\s+another)\b|\bhead[- ]on\b|\bapproach\w*\b"
    r"|\bopposite\s+directions?\b",
    re.IGNORECASE,
)


def _meeting(stated: Stated, held: Mapping[str, Given]) -> bool:
    """Two bodies moving toward each other at steady speeds: a chase (one from behind, the
    same way), a pair the words never send toward each other, or one that speeds up, slows
    or starts from rest ("where do they meet if the second brakes?") is another motion."""
    text = stated.text
    return (
        _SAME_WAY.search(text) is not None
        or _TOWARD.search(text) is None
        or read_motion(text).changes_speed
    )


def _hanging_spring(stated: Stated, held: Mapping[str, Given]) -> bool:
    """One mass hanging from one spring: a spring the words never hang, or two springs
    (in series, in parallel), is another oscillator."""
    text = stated.text
    return _HANGING.search(text) is None or _SPRINGS.search(text) is not None


def _none(stated: Stated, held: Mapping[str, Given]) -> bool:
    return False


GUARDS: dict[str, Guard] = {
    "free_fall": _free_fall,
    "projectile": _projectile,
    "incline": _incline,
    "collision": _collision,
    "refraction": _refraction,
    "lens": _lens,
    "concave_mirror": _concave_mirror,
    "pendulum": _pendulum,
    "atwood": _atwood,
    "orbit": _none,
    "meeting": _meeting,
    "hanging_spring": _hanging_spring,
    "banked_curve": _none,
    "table_pulley": _table_pulley,
}
