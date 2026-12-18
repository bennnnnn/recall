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

Read here, and only when every part is placed beyond doubt: forces at positions, the pivot at
one, the body's weight given or asked, one unknown, and the two moments that turn it, one on
each side. Each force is owned by the one place in its own clause, and each place owns at most
one force; the body's own weight is the occurrence its words name ("a rule weighing 2 N"),
never a load of the same size; places counted from an end are counted from the same end. A
body neither light nor uniform weighs where nothing says, unless its middle is the pivot.
Anything else (a mass for a weight, a place asked for, three turning moments, two unknowns, a
force in no place's clause) is declined, and a question whose places are marks on a scale is
declined whole: no other reader takes those marks for arms (``marks_a_scale``, ``unread``).
"""

from __future__ import annotations

import itertools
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
    r"(?:(left|right|zero|first|same)\s+)?end\b",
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
# A force and its unit, case kept: "2 N", "0.1 kN", "50 mN", "3 newtons".
_FORCE = re.compile(rf"(?<![\w.])({NUMBER})\s*(?:(k|M|m)?N\b|([Kk]ilo|[Mm]illi)?[Nn]ewtons?\b)")
_PREFIX = {"k": 1e3, "kilo": 1e3, "M": 1e6, "m": 1e-3, "milli": 1e-3}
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
# The body's own weight, by words that name it the body's: "a rule weighing 2 N", "a rod of
# weight 5 N", "the beam, which weighs 40 N", "a 2 N uniform rule", "the weight of the rule
# is 2 N". Never "a rule carrying (or with) a weight of 0.5 N": that weight is a load.
_BODY_WEIGHT_GIVEN = re.compile(
    rf"\b(?:{_BODY})(?:\s*,)?(?:\s+(?:which|that))?\s+(?:weigh(?:s|ing)|of\s+weight"
    rf"|(?:has|having)\s+(?:a\s+)?weight\s+(?:of\s+)?)\s*(?P<a>{NUMBER}\s*\w+)"
    rf"|(?<![\w.])(?P<b>{NUMBER}\s*(?:k|M|m)?N)\s+(?:uniform\s+)?(?:{_BODY})\b"
    rf"|\bweight\s+of\s+the\s+(?:uniform\s+)?(?:{_BODY})\s+is\s+(?P<c>{NUMBER}\s*\w+)",
)
_WHERE = re.compile(r"\bwhere\b|\bwhich\s+mark\b|\bwhat\s+(?:mark|position|point)\b", re.I)
# Where one clause ends and the next starts: a stop (never a decimal point), a comma, a
# semicolon, or a word that joins two clauses.
_CLAUSE_END = re.compile(
    r"[,;:?!]|(?<!\d)\.|\.(?!\d)|\b(?:and|when|while|whereas|but|with|then|so|until)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _Place:
    start: int
    end: int
    value: float  # in metres from the scale's zero, or from the end it is counted from
    unit: str
    origin: str  # "zero" for a mark or an x; the end a distance is counted from otherwise


@dataclass(frozen=True)
class _Force:
    start: int
    end: int
    newtons: float


def _metres(value: float, unit: str) -> float:
    lower = unit.lower()
    if lower.startswith(("cm", "centi")):
        return value / 100.0
    if lower.startswith(("mm", "milli")):
        return value / 1000.0
    return value


def _origin(found: re.Match[str]) -> str:
    """The end a place is counted from: the zero end for a mark, an x or "at 30 cm"; for "2
    m from the right end" the right; for "one", "that" or no end named, an end (one end, the
    same each time it is written so)."""
    if found.re is not _FROM_END:
        return "zero"
    end = (found.group(3) or "").lower()
    return {"left": "zero", "zero": "zero", "first": "zero", "right": "right"}.get(end, "an end")


def _places(text: str) -> tuple[list[_Place], bool]:
    """Every position written on a scale, and whether the scale is the question's own: a
    mark, an x, a place from an end, or the pivot placed "at 30 cm"."""
    marked = [
        _Place(m.start(), m.end(), _metres(float(m.group(1)), m.group(2)), m.group(2), _origin(m))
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
        _Place(m.start(), m.end(), _metres(float(m.group(1)), m.group(2)), m.group(2), "zero")
        for m in _AT.finditer(text)
        if not any(place.start <= m.start(1) < place.end for place in marked)
        and m.start() not in taken
    ]
    return sorted([*marked, *loose], key=lambda place: place.start), True


def positions_on_a_scale(text: str) -> bool:
    """The question writes places as positions on a scale (the module docstring)."""
    return _places(text)[1] and _PIVOT.search(text) is not None


def marks_a_scale(text: str) -> bool:
    """A body on a pivot whose places are marks on a scale ("the 30 cm mark", "x = 30 cm"):
    positions no arm is ever read from but by ``scale_moment_intent``. A distance "from that
    end" is an arm when the pivot is at that end, so it alone marks no scale."""
    return _PIVOT.search(text) is not None and any(
        pattern.search(text) for pattern in (_MARK, _AT_X)
    )


def scale_spans(text: str) -> list[tuple[int, int]]:
    """Where the positions and the body's length are written, when this reader reads the
    question: places it made arms of, never lengths of their own (``accounting``)."""
    if scale_moment_intent(text) is None:
        return []
    places = [(place.start, place.end) for place in _places(text)[0]]
    length = _BODY_LENGTH.search(text)
    return [*places, *([length.span()] if length is not None else [])]


def _middle(text: str) -> float | None:
    """Where a uniform body's weight acts on its own scale, in metres: half its length."""
    if _METRE_RULE.search(text):
        return 0.5
    found = _BODY_LENGTH.search(text)
    if found is None:
        return None
    groups = [group for group in found.groups() if group is not None]
    return _metres(float(groups[0]), groups[1]) / 2


def _newtons(found: re.Match[str]) -> float:
    prefix = found.group(2) or (found.group(3) or "").lower()
    return float(found.group(1)) * _PREFIX.get(prefix, 1.0)


def _body_weight(text: str) -> tuple[float | None, tuple[int, int] | None, bool]:
    """The body's own weight in newtons and where its value is written; the flag is False
    when its words name one this reader cannot read as a force ("weighing 2 kg")."""
    given = _BODY_WEIGHT_GIVEN.search(text)
    if given is None:
        return None, None, True
    group = next(name for name in ("a", "b", "c") if given.group(name) is not None)
    force = _FORCE.match(given.group(group))
    if force is None or force.end() != len(given.group(group).rstrip()):
        return None, None, False
    return _newtons(force), given.span(group), True


def _clauses(text: str) -> list[tuple[int, int]]:
    cuts = [0, *(found.start() for found in _CLAUSE_END.finditer(text)), len(text)]
    return list(itertools.pairwise(cuts))


def _owned(
    text: str, places: list[_Place], pivot: _Place, forces: list[_Force]
) -> tuple[list[tuple[float, _Place]], list[_Place]] | None:
    """Each force with the one place in its clause, and the places no force is written by;
    None when a clause holds a force and no place or more than one, or two forces."""
    known: list[tuple[float, _Place]] = []
    unknown: list[_Place] = []
    for start, end in _clauses(text):
        here = [place for place in places if place is not pivot and start <= place.start < end]
        pulls = [force for force in forces if start <= force.start < end]
        if not pulls:
            unknown.extend(here)
        elif len(pulls) == 1 and len(here) == 1:
            known.append((pulls[0].newtons, here[0]))
        else:
            return None  # a force in a clause that places it nowhere, or not one to one
    return known, unknown


def scale_moment_intent(text: str) -> PhysicsIntent | None:
    """The balance of moments read off positions on a scale; None when the question writes
    none, or one this reader cannot place beyond doubt (the module docstring)."""
    places, scaled = _places(text)
    if not scaled or not _PIVOT.search(text) or _MASS.search(text) or _WHERE.search(text):
        return None
    if len({place.origin for place in places}) != 1:
        return None  # counted from two ends, or from an end and the zero mark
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
    weight, weight_at, readable = _body_weight(text)
    if not readable:
        return None
    forces = [
        _Force(found.start(), found.end(), _newtons(found))
        for found in _FORCE.finditer(text)
        if weight_at is None or not weight_at[0] <= found.start() < weight_at[1]
    ]
    owned = _owned(text, places, pivot, forces)
    if owned is None:
        return None
    known = [(force, place.value - pivot.value) for force, place in owned[0]]
    unknown = [place.value - pivot.value for place in owned[1]]
    return _balanced(text, places, pivot, known, unknown, weight)


def _balanced(
    text: str,
    places: list[_Place],
    pivot: _Place,
    known: list[tuple[float, float]],
    unknown: list[float],
    weight: float | None,
) -> PhysicsIntent | None:
    """The two turning moments, the body's own weight placed at its middle."""
    light = _LIGHT.search(text) is not None
    uniform = _UNIFORM.search(text) is not None and not light
    asked_body = _BODY_WEIGHT_ASKED.search(text) is not None
    middle = _middle(text)  # half its length from either end
    if light:
        if asked_body or weight is not None:
            return None  # a light body with a weight: nothing to read
    elif middle is None:
        return None  # its weight acts where nothing places
    elif not math.isclose(middle, pivot.value):
        if not uniform:
            return None  # neither light nor uniform: its weight acts where nothing says
        arm = middle - pivot.value
        if asked_body:
            if weight is not None:
                return None
            unknown = [*unknown, arm]
        elif weight is not None:
            known = [*known, (weight, arm)]
        else:
            return None  # its weight turns it too, by an amount nothing states
    elif asked_body or weight is not None:
        return None  # its weight acts at the pivot: it turns nothing and nothing finds it
    turning = [k for k in known if not math.isclose(k[1], 0.0, abs_tol=1e-12)]
    if len(turning) != 1 or len(unknown) != 1 or math.isclose(unknown[0], 0.0, abs_tol=1e-12):
        return None
    force, arm = turning[0]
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
