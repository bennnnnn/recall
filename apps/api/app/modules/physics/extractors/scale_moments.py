# ruff: noqa: RUF001 -- questions write a curly apostrophe.
"""Moments about a pivot whose places are written as positions on a scale.

"A uniform metre rule is pivoted at the 30 cm mark and balances when a 0.5 N weight hangs at
the 10 cm mark. Weight of the rule?" was read with 10 cm and 30 cm as the two arms and
checked 0.17 N; the arms are 20 cm and 20 cm (the rule's own weight acts at its 50 cm mark),
and the answer 0.5 N (physics round, 2026-12-17). A place written as a mark or a reading on
a scale ("the 30 cm mark", "at the 0.3 m point", "x = 30 cm", "at 30 cm" once the pivot is
placed so, "2 m from one end") is a position, never an arm: each arm is a position less the
pivot's. A uniform rule, rod, beam or plank weighs at its middle, so its own weight is one of
the moments unless it is light or its middle is the pivot.

Read here: forces in newtons at positions, the pivot at one, the body's weight given or
asked, one unknown (the body's weight or a force at a position), and the two moments that
turn it, one on each side. Anything else written on a scale (a mass for a weight, a place
asked for, three turning moments, a body whose middle cannot be placed) is declined: no
reader takes those positions for arms (``positions_on_a_scale``, ``unread``).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.modules.physics.extractors.unit_patterns import MASS_UNITS, NUMBER
from app.modules.physics.schemas import PhysicsIntent

_LENGTH = r"cm|mm|m(?![a-z/])|centimet(?:re|er)s?|millimet(?:re|er)s?|met(?:re|er)s?"
# A place on a scale: "the 30 cm mark", "the 0.3 m point", "the 40 cm reading".
_MARK = re.compile(
    rf"(?:\bthe\s+|\bits\s+)?({NUMBER})\s*({_LENGTH})\s*(?:-\s*)?"
    r"(?:mark|point|reading|graduation|division|position|line)\b",
    re.IGNORECASE,
)
# "x = 30 cm"; "2 m from one end", "0.4 m from the left end", "from end A".
_AT_X = re.compile(rf"\bx\s*=\s*({NUMBER})\s*({_LENGTH})\b", re.IGNORECASE)
_FROM_END = re.compile(
    rf"\b({NUMBER})\s*({_LENGTH})\s+from\s+(?:the\s+|one\s+|its\s+|that\s+|the\s+same\s+)?"
    r"(?:(?:left|right|zero|first|same)\s+)?end\b",
    re.IGNORECASE,
)
# "at 30 cm", a place once the pivot is placed on the scale: never "30 cm from the pivot".
_AT = re.compile(
    rf"\bat\s+(?:the\s+)?({NUMBER})\s*({_LENGTH})\b(?!\s*(?:from|away|to\s+the|left|right|of\b))",
    re.IGNORECASE,
)
_PIVOT = re.compile(
    r"\b(?:pivot(?:ed|s)?|fulcrum|knife[\s-]?edge|wedge|support(?:ed|s)?|balanced?|balances"
    r"|suspended|hung\s+from\s+a\s+string|hangs\s+from\s+a\s+string)\b",
    re.IGNORECASE,
)
_FORCE = re.compile(rf"(?<![\w.])({NUMBER})\s*(?:N|newtons?)\b", re.IGNORECASE)
_MASS = re.compile(rf"(?<![\w.])({NUMBER})\s*(?:{MASS_UNITS})\b", re.IGNORECASE)
_BODY = (
    r"(?:metre|meter)\s+(?:rule|ruler|stick)"
    r"|rule|ruler|stick|rod|beam|plank|bar|pole|see-?saw|lever|board"
)
_UNIFORM = re.compile(rf"\buniform\b[^.?!]{{0,40}}?\b(?:{_BODY})\b", re.IGNORECASE)
_METRE_RULE = re.compile(r"\b(?:metre|meter)\s+(?:rule|ruler|stick)\b", re.IGNORECASE)
_BODY_LENGTH = re.compile(
    rf"\b({NUMBER})\s*({_LENGTH})(?:\s+|-)long\b|\b(?:length|long)\s+(?:of\s+|is\s+)?({NUMBER})\s*"
    rf"({_LENGTH})\b|\b({NUMBER})\s*({_LENGTH})\s+(?:uniform\s+)?(?:{_BODY})\b",
    re.IGNORECASE,
)
_LIGHT = re.compile(
    r"\blight\s+(?:\w+\s+)?(?:" + _BODY + r")\b|\bweightless\b|\bnegligible\s+(?:weight|mass)\b"
    r"|\bignor\w*\s+(?:its|the)\s+(?:own\s+)?(?:weight|mass)",
    re.IGNORECASE,
)
_BODY_WEIGHT_ASKED = re.compile(
    rf"\b(?:weight|mass)\s+of\s+(?:the\s+)?(?:uniform\s+)?(?:{_BODY})\b"
    rf"|\b(?:{_BODY})(?:['’]s)\s+(?:own\s+)?(?:weight|mass)\b"
    rf"|\bhow\s+(?:heavy|much)\s+(?:is|does)\s+(?:the\s+)?(?:{_BODY})\b",
    re.IGNORECASE,
)
_BODY_WEIGHT_GIVEN = re.compile(
    rf"\b(?:{_BODY})\b[^.?!\d]{{0,30}}?\b(?:weigh(?:s|ing)?|weight(?:\s+(?:of|is))?)\s*({NUMBER})\s*"
    r"(?:N|newtons?)\b"
    rf"|\b({NUMBER})\s*(?:N|newtons?)\s+(?:uniform\s+)?(?:{_BODY})\b",
    re.IGNORECASE,
)
_WHERE = re.compile(r"\bwhere\b|\bwhich\s+mark\b|\bwhat\s+(?:mark|position|point)\b", re.I)
# How far a value may sit from what it owns: the same clause, a few words.
_REACH = 60


@dataclass(frozen=True)
class _Place:
    start: int
    end: int
    value: float  # in the scale's unit
    unit: str


def _metres(value: float, unit: str) -> float:
    lower = unit.lower()
    if lower.startswith(("cm", "centi")):
        return value / 100.0
    if lower.startswith(("mm", "milli")):
        return value / 1000.0
    return value


def _places(text: str) -> tuple[list[_Place], bool]:
    """Every position written on a scale, and whether the scale is the question's own: a
    mark, an x, a place from an end, or the pivot placed "at 30 cm"."""
    marked = [
        _Place(m.start(), m.end(), _metres(float(m.group(1)), m.group(2)), m.group(2))
        for pattern in (_MARK, _AT_X, _FROM_END)
        for m in pattern.finditer(text)
    ]
    pivot_at = [
        m
        for m in _AT.finditer(text)
        if (pivot := _PIVOT.search(text, max(0, m.start() - 25), m.start())) is not None
        and not _FORCE.search(text, pivot.end(), m.start())
    ]
    if not marked and not pivot_at:
        return [], False
    taken = {place.start for place in marked}
    loose = [
        _Place(m.start(), m.end(), _metres(float(m.group(1)), m.group(2)), m.group(2))
        for m in _AT.finditer(text)
        if not any(place.start <= m.start(1) < place.end for place in marked)
        and m.start() not in taken
    ]
    return sorted([*marked, *loose], key=lambda place: place.start), True


def positions_on_a_scale(text: str) -> bool:
    """The question writes places as positions on a scale (the module docstring): no arm is
    read from them but by ``scale_moment_intent``."""
    return _places(text)[1] and _PIVOT.search(text) is not None


def scale_spans(text: str) -> list[tuple[int, int]]:
    """Where the positions and the body's length are written, when this reader reads the
    question: places it made arms of, never lengths of their own (``accounting``)."""
    if not positions_on_a_scale(text) or scale_moment_intent(text) is None:
        return []
    places = [(place.start, place.end) for place in _places(text)[0]]
    length = _BODY_LENGTH.search(text)
    return [*places, *([length.span()] if length is not None else [])]


def _owner(text: str, place: _Place, values: list[re.Match[str]]) -> re.Match[str] | None:
    """The value written just before ``place`` in its clause, with no other place between."""
    before = [
        value
        for value in values
        if value.end() <= place.start
        and place.start - value.end() <= _REACH
        and not re.search(r"[.;?!]", text[value.end() : place.start])
    ]
    return before[-1] if before else None


def _middle(text: str) -> float | None:
    """Where a uniform body's weight acts on its own scale, in metres: half its length."""
    if _METRE_RULE.search(text):
        return 0.5
    found = _BODY_LENGTH.search(text)
    if found is None:
        return None
    groups = [group for group in found.groups() if group is not None]
    return _metres(float(groups[0]), groups[1]) / 2


def scale_moment_intent(text: str) -> PhysicsIntent | None:
    """The balance of moments read off positions on a scale; None when the question writes
    none, or one this reader cannot place (the module docstring)."""
    places, scaled = _places(text)
    if not scaled or _MASS.search(text) or _WHERE.search(text):
        return None
    pivot = next(
        (
            place
            for place in places
            if (found := _PIVOT.search(text, max(0, place.start - 45), place.start)) is not None
            and not _FORCE.search(text, found.end(), place.start)
        ),
        None,
    )
    if pivot is None:
        return None
    forces = list(_FORCE.finditer(text))
    known: list[tuple[float, float, str]] = []  # (force N, arm m, its unit)
    unknown: list[float] = []  # arms of a force asked at a place
    for place in places:
        if place is pivot:
            continue
        owner = _owner(text, place, forces)
        if owner is None:
            unknown.append(place.value - pivot.value)
        else:
            known.append((float(owner.group(1)), place.value - pivot.value, place.unit))
    return _balanced(text, places, pivot, known, unknown)


def _balanced(
    text: str,
    places: list[_Place],
    pivot: _Place,
    known: list[tuple[float, float, str]],
    unknown: list[float],
) -> PhysicsIntent | None:
    """The two turning moments, the body's own weight placed at its middle."""
    uniform = _UNIFORM.search(text) is not None and _LIGHT.search(text) is None
    asked_body = _BODY_WEIGHT_ASKED.search(text) is not None
    given = _BODY_WEIGHT_GIVEN.search(text)
    if asked_body or given is not None:
        if not uniform:
            return None  # its weight acts where nothing says
        middle = _middle(text)
        if middle is None:
            return None
        arm = middle - pivot.value
        if asked_body or given is None:
            unknown = [arm]
        else:
            weight = float(given.group(1) or given.group(2))
            known = [k for k in known if not math.isclose(k[0], weight)] + [(weight, arm, "m")]
    elif uniform and not math.isclose(_middle(text) or -1.0, pivot.value):
        return None  # its weight turns it too, by an amount nothing states
    turning = [k for k in known if not math.isclose(k[1], 0.0, abs_tol=1e-12)]
    unknown = [arm for arm in unknown if not math.isclose(arm, 0.0, abs_tol=1e-12)]
    stated = {float(m.group(1)) for m in _FORCE.finditer(text)}
    used = {k[0] for k in known}
    if len(turning) != 1 or len(unknown) != 1 or not stated <= used:
        return None
    force, arm, _unit = turning[0]
    if (arm < 0) == (unknown[0] < 0):
        return None  # both turn it the same way: no balance
    # The arms in the scale's own unit when it writes one ("20 cm"), else in metres.
    units = {place.unit.lower() for place in [pivot, *places]}
    unit = units.pop() if len(units) == 1 else "m"
    scale = _metres(1.0, unit)
    return PhysicsIntent(
        kind="torque",
        physics_op="moment_balance",
        physics_params={
            "F1": force,
            "d1": round(abs(arm) / scale, 9),
            "d2": round(abs(unknown[0]) / scale, 9),
        },
        physics_units={"F1": "N", "d1": unit, "d2": unit},
        operation="solve",
    )
