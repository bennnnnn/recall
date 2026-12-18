"""The g a question means: one it states, the body it names, or Earth's."""

from __future__ import annotations

import re

from app.modules.physics.bodies import SCHOOL_GRAVITY, names_our_moon
from app.modules.physics.extractors.stated_constant import (
    GRAVITY,
    stated_at,
    stated_spans,
    stated_value,
    unread,
)
from app.services.text.text_match import word_index

EARTH_G = SCHOOL_GRAVITY["earth"]


def gravity_at(text: str, start: int, end: int) -> bool:
    """The value written at ``start:end`` is the g this reader reads: the one place a stated
    g is told from any other acceleration, for the binder as for ``detect_gravity``."""
    return stated_at(text, GRAVITY, start, end)


def stated_gravity_spans(text: str) -> list[tuple[int, int]]:
    """Where each stated g is written, its label, value and unit: one per value, for a
    reader that accounts for every number a question states (``request``)."""
    return stated_spans(text, GRAVITY)


def stated_gravity(text: str) -> float | None:
    """A gravity value the user wrote, in m/s²: "g = 1.6", "gravity = 1.62", "g = 32 ft/s^2".

    The unit after it is read by the shared table: "g = 32 ft/s^2" was taken as
    32 m/s² (audit 2026-11-07). One nothing reads states no g (``gravity_unit_unread``).
    """
    return stated_value(text, GRAVITY)


def gravity_unit_unread(text: str) -> bool:
    """A g is written in a unit that is no acceleration the shared reader knows."""
    return unread(text, GRAVITY)


def detect_gravity(text: str) -> float:
    """If the user named a gravity value, use it; else the named body's, else 9.81 m/s^2."""
    stated = stated_gravity(text)
    if stated is not None:
        return stated
    lower = text.lower()
    # Only Earth's Moon has the Moon's g: "a moon of Jupiter" is another body.
    if names_our_moon(lower) and not _only_set_aside(lower, "moon"):
        return SCHOOL_GRAVITY["moon"]
    if word_index(lower, "mars") != -1 and not _only_set_aside(lower, "mars"):
        return SCHOOL_GRAVITY["mars"]
    return EARTH_G


# A world the question names without its g: "on planet X", "an unknown planet", "an asteroid".
_A_WORLD = re.compile(r"\b(?:planet|asteroid)s?\b", re.IGNORECASE)


def names_a_gravity(text: str) -> bool:
    """The question sets its scene under a gravity of its own: a g it states, the Moon or
    Mars (``detect_gravity``), another named planet or star, or a world it names without its
    g ("on planet X"). A stated acceleration there may be its g ("on Jupiter, where the
    acceleration is 24.8 m/s²")."""
    from app.modules.physics.bodies import central_body

    return (
        detect_gravity(text) != EARTH_G
        or central_body(text.lower()) is not None
        or _A_WORLD.search(text) is not None
    )


def _only_set_aside(lower: str, body: str) -> bool:
    """Every mention of ``body`` owns something the question sets aside: "Ignoring the Moon's
    1.6 m/s², a ball is dropped on Earth" fell under the Moon's g, 5 s for 2.02 s (review
    2026-11-07)."""
    from app.modules.physics.set_aside import set_aside_owner

    return all(
        set_aside_owner(lower, found.start()) for found in re.finditer(rf"\b{body}\b", lower)
    )
