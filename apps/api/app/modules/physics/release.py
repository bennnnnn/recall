"""A body let go under gravity: the one reader the solve's refusals and the drawn drop share.

A fall at g is a body released from rest that gravity alone moves. Anything else acting on
it, or carrying it as it leaves, makes it another motion, which neither a free-fall law
answers nor the drop scene draws: drag said to act, a parachute (unless the question sets
drag aside),
a slope it moves along, a carrier moving sideways or rising ("dropped from a plane flying
horizontally", "a balloon rising at 5 m/s"), or a stated acceleration that is not its g.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable

from app.modules.physics.bodies import names_body_without_school_gravity, names_two_school_gravities
from app.modules.physics.extractors.kinematics import gravity_moves_it
from app.modules.physics.extractors.surface_gravity import (
    detect_gravity,
    gravity_unit_unread,
    stated_gravity,
)
from app.modules.physics.force_mentions import air_resistance_set_aside, air_resistance_stated
from app.modules.physics.givens import scan_givens
from app.modules.physics.scene_drawing.values import plain_text, starts_from_rest

# A body let go with no speed of its own: "is dropped from 20 m", "released from a bridge".
_LET_GO = re.compile(r"\b(?:dropped|released|let\s+go)\b", re.IGNORECASE)
_VEHICLE = (
    r"(?:plane|aircraft|aeroplane|airplane|jet|helicopter|train|car|truck|lorry|bus|ship|boat"
    r"|vehicle|platform|balloon|lift|elevator)"
)
# What carries the body as it is let go moves, so it leaves moving: "from a plane flying
# horizontally", "a moving train", "a balloon rising at 5 m/s".
# A sideways motion counts only as a carrier's ("a plane flying horizontally"): a stone
# thrown horizontally from a cliff, or a ball rolling off a horizontal table, is a launch the
# reading takes, not a carrier (review of #3114).
_CARRIED = re.compile(
    rf"\b{_VEHICLE}\b[^.?!]{{0,40}}?\b(?:horizontal(?:ly)?|sideways|flying|cruising|in\s+flight)\b"
    rf"|\b(?:flying|cruising)\s+(?:\w+\s+)?{_VEHICLE}\b"
    rf"|\b(?:moving|travell?ing|speeding|passing|rising|ascending|descending)\s+(?:\w+\s+)?"
    rf"{_VEHICLE}\b"
    rf"|\b{_VEHICLE}\s+(?:that\s+is\s+|which\s+is\s+)?"
    r"(?:moving|travell?ing|speeding|rising|ascending|descending)\b",
    re.IGNORECASE,
)
# Held up as it falls: a parachute, a skydiver (drag by another name).
_HELD_UP = re.compile(r"\b(?:parachut\w*|skydiv\w*)\b", re.IGNORECASE)
# Moving along a slope, never only leaving the top of one ("dropped from the top of a hill").
# A slope it only stands on ("a cliff on the hillside", "a climber on a slope drops a rock")
# is no path: "on" counts only after a verb of moving along it (review of #3114).
_SLOPE = (
    r"(?:the\s+|a\s+|an\s+)?(?:[\w-]+\s+){0,2}?(?:incline[sd]?|slopes?|ramps?|hills?(?:side)?)\b"
)
_ALONG_A_SLOPE = re.compile(
    rf"\b(?:down|up|along)\s+{_SLOPE}"
    rf"|\b(?:slid\w*|slides?|roll\w*|mov\w*|glid\w*|travel\w*|skid\w*)\s+(?:on|onto)\s+{_SLOPE}"
    r"|\binclined\s+plane\b",
    re.IGNORECASE,
)
_ACCELERATION = "[length]^1 * [time]^-2"


def released_from_rest(text: str) -> bool:
    """The body starts from rest ("released from rest", "falls from rest", the scenes'
    ``starts_from_rest``) or is let go ("dropped")."""
    return starts_from_rest(text) or _LET_GO.search(plain_text(text)) is not None


def falls_at_g(acceleration: float, text: str, g: float | None = None) -> bool:
    """``acceleration`` is the fall's own g: ``g`` when a reading took one (a planet's 4 m/s²
    "a dropped rock accelerates at"), else the one the question states, else its body's."""
    return math.isclose(abs(acceleration), g or detect_gravity(text), rel_tol=0.01)


def _accelerations(text: str) -> list[float]:
    return [
        given.si
        for given in scan_givens(plain_text(text))
        if given.dimension == _ACCELERATION and given.si is not None
    ]


def fall_disturbed(
    text: str,
    *,
    launched: bool = False,
    moving: bool = True,
    speeds: bool = True,
    g: float | None = None,
) -> bool:
    """Something but gravity acts on the fall, or carries the body as it leaves: for a law
    of its speed or its place (``speeds``), drag in the motion or a parachute (unless drag is
    set aside), never for its energy at a height alone (a skydiver's mgh in the plane, review
    of #3114); a stated acceleration that is not its g (the reading's ``g`` when it took
    one); and for where and when it gets somewhere (``moving``), a slope it moves along or a
    carrier moving sideways or rising, unless the reading ``launched`` it at the carrier's
    speed."""
    lower = text.lower()
    held_up = _HELD_UP.search(lower) is not None and not air_resistance_set_aside(lower)
    return (
        (speeds and (air_resistance_stated(lower) or held_up))
        or not all(falls_at_g(acceleration, text, g) for acceleration in _accelerations(text))
        or (moving and _ALONG_A_SLOPE.search(lower) is not None)
        or (moving and not launched and _CARRIED.search(lower) is not None)
    )


def is_vertical_release(text: str, accelerations: Iterable[float] = ()) -> bool:
    """A body released from rest that gravity alone moves straight down, at ``accelerations``
    too (the reading's own a, which is the fall's g: "it accelerates at 10 m/s²" is solved
    and drawn at 10, review of #3114)."""
    if not released_from_rest(text) or not gravity_moves_it(text.lower()):
        return False
    taken = [abs(acceleration) for acceleration in accelerations]
    if gravity_unit_unread(text) or (
        stated_gravity(text) is None
        and not (taken and _accelerations(text))
        and (
            names_body_without_school_gravity(text.lower())
            or names_two_school_gravities(text.lower())
        )
    ):
        return False
    g = taken[0] if taken else None
    return not fall_disturbed(text, g=g) and all(
        falls_at_g(acceleration, text, g) for acceleration in taken
    )
