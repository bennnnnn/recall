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

import re
from collections.abc import Callable, Mapping

from app.modules.physics.catalog import formula_spec
from app.modules.physics.extractors.optics_laws import ray_angle_role
from app.modules.physics.motion import read_motion
from app.modules.physics.release import is_vertical_release
from app.modules.physics.scene_drawing.values import Stated, dimension_of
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
    r"\bsame\s+(?:direction|way)\b|\bfrom\s+behind\b|\bcatch(?:es)?\s+up\b|\bovertak"
    r"|\brear-?ends?\b",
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
_HUNG = re.compile(r"\b(?:hang|hangs|hanging|hung|suspended)\b", re.I)
_VERTICAL_SPRING = re.compile(
    r"\boscillat\w*\s+vertically\b|\bvertical(?:ly)?\s+(?:oscillat|bob)\w*|\bbob\w*\s+up\s+and\s+down\b"
    r"|\bvertical\s+spring\b",
    re.I,
)
# A surface or rig the mass is on instead: a block on a table tied to a spring on a wall, a
# hanging mass over a pulley (review of #3127). Only a surface the mass is on: "a horizontal
# ceiling", "near the Earth's surface" or "above the floor" hang it still (round 2).
_NOT_HUNG = re.compile(
    r"\b(?:on|along|across|up|down)\s+(?:a|an|the)\s+(?:[\w-]+\s+){0,2}?"
    r"(?:table|floor|surface|incline|slope|ramp|ground|track|bench)\b"
    r"|\bpulley|\bhorizontal\s+spring\b|\b(?:lies|lying|laid)\s+flat\b",
    re.I,
)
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


# A change of height can also describe motion constrained to a track,
# an elastic connection, or a swing. Its height does not set a flight path.
_CONSTRAINED = re.compile(
    r"\b(?:pendulums?|swings?|swinging|springs?|tethers?|tracks?|rails?|guides?|"
    r"hinges?|pivots?|attached|tied|suspended)\b",
    re.I,
)


def free_release(text: str, accelerations: tuple[float, ...] = ()) -> bool:
    return not (_CONNECTED.search(text) or _CONSTRAINED.search(text)) and is_vertical_release(
        text, accelerations
    )


def _free_fall(stated: Stated, held: Mapping[str, Given]) -> bool:
    g = held.get("g")
    taken = () if g is None or g.si is None else (g.si,)
    return not free_release(stated.text, taken)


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


def angle_role(stated: Stated, angle: Given) -> str | None:
    """Bind only the given's clause. A later question can name the opposite angle."""
    sentence = re.split(r"[;?!\n]|\.(?!\d)", stated.text[: angle.start])[-1]
    role = ray_angle_role(sentence.rsplit(",", 1)[-1])
    if role is None and (rays := list(_NAMED_RAY.finditer(sentence))):
        # "The transmitted ray makes an angle, measured from the normal, of 60°".
        return ray_angle_role(rays[-1].group())
    return role


_NAMED_RAY = re.compile(
    r"\b(?:\w+\s+)?(?:ray|beam)\b|\bangle\s+of\s+(?:incidence|reflection|refraction)\b", re.I
)


def _refraction(stated: Stated, held: Mapping[str, Given]) -> bool:
    angle = held.get("angle")
    if angle is not None and angle_role(stated, angle) not in {None, "incidence"}:
        return True
    return invalid_interface(stated, held)


def invalid_interface(stated: Stated, held: Mapping[str, Given]) -> bool:
    """An angle from the normal, from the medium named first into the one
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


# Two bodies the words send apart: they never meet. "Separated by 500 m" is a distance.
_APART = re.compile(
    r"\baway\s+from\s+(?:each\s+other|one\s+another)\b|\b(?:mov|driv|walk|run|travel)\w*\s+apart\b"
    r"|\bseparat(?:es?|ing)\b|\brecede\w*|\bdiverg\w*",
    re.IGNORECASE,
)


# One body starting after the other: "leaves a minute later", "a 2 s head start", "the
# second waits 2 s".
_DELAYED = re.compile(
    r"\b(?:later|earlier|sooner|delay\w*|head[- ]start|wait(?:s|ed|ing)?)\b", re.IGNORECASE
)


def _meeting(stated: Stated, held: Mapping[str, Given]) -> bool:
    """Two bodies moving toward each other at steady speeds, both from the start: a chase
    (one from behind, the same way), a pair the words never send toward each other or send
    apart, one that speeds up, slows, starts from rest or turns round ("where do they meet
    if the second brakes?", "when the first turns around?"), or one that starts later, or a
    time that sets a condition ("if they have driven for 2 s"), is another motion."""
    text = stated.text
    motion = read_motion(text)
    time = dimension_of("s")
    return (
        _SAME_WAY.search(text) is not None
        or _TOWARD.search(text) is None
        or _APART.search(text) is not None
        or motion.changes_speed
        or motion.turns_round
        or _DELAYED.search(text) is not None
        or any(given.dimension == time and stated.sets_condition(given) for given in stated.left)
    )


def hangs_from_a_spring(text: str) -> bool:
    """The words hang a mass from a spring ("hangs from", "suspended", "oscillates
    vertically"), on no table, floor, slope or pulley. The one hang rule: the guard below and
    the solve's picture (``request_context``) both ask it."""
    return (
        _HUNG.search(text) is not None or _VERTICAL_SPRING.search(text) is not None
    ) and _NOT_HUNG.search(text) is None


_UNLOADED_LENGTH = re.compile(
    r"\b(?:natural|unstretched|un-stretched|unloaded|relaxed|original|free)\s+length\b",
    re.IGNORECASE,
)


def swings_from_unloaded_length(text: str) -> bool:
    """A hanging mass let go at a stretch counted from the spring's own length. It swings about
    where its weight already holds it, mg/k lower, so that stretch is not its amplitude: 0.5 kg
    on 200 N/m let go 5 cm past the natural length reaches 0.51 m/s, not the 1 m/s of a 5 cm
    swing."""
    return hangs_from_a_spring(text) and _UNLOADED_LENGTH.search(text) is not None


def _hanging_spring(stated: Stated, held: Mapping[str, Given]) -> bool:
    """One mass hanging from one spring: a spring the words never hang, or two springs
    (in series, in parallel), is another oscillator."""
    text = stated.text
    return not hangs_from_a_spring(text) or _SPRINGS.search(text) is not None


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
