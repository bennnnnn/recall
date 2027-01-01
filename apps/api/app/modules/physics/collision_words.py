"""The words a two-body collision is told in, read into the grammar the collision reader binds.

The reader (``request._collision_intent``) binds two bodies, each with its own mass, and
every number in the question. Three ways of telling a collision fall outside that:

* a contact verb in place of "collides": "sticks to", "joins", "couples with", "latches
  onto". These name a collision only when something is moving: "a 0.1 kg magnet sticks to
  a 2 kg door" states no motion and is no collision;
* "an identical cart": the second body's mass is the first's, said once;
* "a 1D collision": the "1" is notation, not a quantity;
* "with right positive": a stated axis, which the reader's own signs (east, right, up
  positive) meet and the stated-axis check holds the reading to.

``collision_text`` gives the question with those read (the identical body's mass written
in, "1D" as "one-dimensional"), or None when it tells no collision of two stated masses.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from app.modules.physics.extractors.momentum import _COLLISION_SUBJECT_RE, CONTACT_WORDS
from app.modules.physics.extractors.unit_patterns import (
    MASS_UNITS,
    NUMBER,
    VELOCITY_UNIT_PATTERN,
)
from app.modules.physics.schemas import PhysicsIntent
from app.services.formal.motion_axis import without_axis

_MASS = re.compile(rf"({NUMBER})\s*({MASS_UNITS})(?![A-Za-z0-9/^])", re.IGNORECASE)
_SPEED = re.compile(rf"{NUMBER}\s*(?:{VELOCITY_UNIT_PATTERN})(?![A-Za-z0-9/^])", re.IGNORECASE)
_CONTACT = re.compile(CONTACT_WORDS, re.IGNORECASE)
# "an identical stationary cart", "another identical ball": a body whose mass is the one
# stated before it.
_IDENTICAL = re.compile(r"\b(?:an?|the|another)\s+identical\b", re.IGNORECASE)
_ONE_DIMENSIONAL = re.compile(r"\b1[\s-]?d\b", re.IGNORECASE)


def _same_masses(text: str) -> str | None:
    """Each "an identical X" given the mass stated last before it; None when none is."""
    pieces: list[str] = []
    last = 0
    for found in _IDENTICAL.finditer(text):
        before = list(_MASS.finditer(text, 0, found.start()))
        if not before:
            return None
        mass = before[-1]
        pieces += [text[last : found.start()], f"a {mass[1]} {mass[2]}"]
        last = found.end()
    return "".join([*pieces, text[last:]])


@dataclass(frozen=True)
class CollisionRead:
    intent: PhysicsIntent | None


def _told(text: str) -> bool:
    return _COLLISION_SUBJECT_RE.search(text) is not None and len(_MASS.findall(text)) >= 2


def told_by_contact(text: str) -> bool:
    """Two stated masses, a speed and a contact verb: a collision only the collision reader
    reads. One it cannot bind declines; no other reader takes it (review of #3109: "sticks to
    a ball moving toward it" was a verified 3.20 m/s for 0.80 m/s, the direction unread)."""
    return (
        _CONTACT.search(text) is not None
        and _SPEED.search(text) is not None
        and len(_MASS.findall(text)) >= 2
    )


def collision_text(text: str) -> str | None:
    """The question as the collision reader binds it, or None when it tells no collision."""
    told = _COLLISION_SUBJECT_RE.search(text) is not None or (
        _CONTACT.search(text) is not None and _SPEED.search(text) is not None
    )
    if not told:
        return None
    bodies = _same_masses(_ONE_DIMENSIONAL.sub("one-dimensional", without_axis(text)))
    if bodies is None or len(_MASS.findall(bodies)) < 2:
        return None
    return bodies


def read_collision(text: str, bind: Callable[[str], PhysicsIntent | None]) -> CollisionRead | None:
    """The collision ``bind`` reads from ``text``; None when the text is no collision.

    A question that tells a collision of two stated masses as written ("collides", "hits",
    or a contact verb beside a speed) is the reader's whether it binds or not: one it cannot
    bind declines. A question that
    is one only as read here (a contact verb, an identical body, "1D", a stated axis) is the
    reader's only when it binds: "a 2 kg ball at 3 m/s hits an identical ball; find its
    momentum" stays the p = mv question it was.
    """
    declines = _told(text) or told_by_contact(text)
    bodies = collision_text(text)
    intent = None if bodies is None else bind(bodies)
    if intent is not None and intent.collision_axis and without_axis(text) != text:
        # A question with its own sign convention asks for a signed component.
        intent = intent.model_copy(update={"collision_axis": None})
    if intent is None and not declines:
        return None
    return CollisionRead(intent)
