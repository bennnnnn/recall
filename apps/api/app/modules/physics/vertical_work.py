"""Identify whose work a vertical motion asks for."""

import re

from app.modules.physics.ask import ask_clause
from app.modules.physics.force_mentions import force_set_aside
from app.modules.physics.motion import read_motion

_WORK = re.compile(r"\bwork\b", re.IGNORECASE)
_NET = re.compile(r"\bnet\s+work\b|\bwork\b[^.?!]{0,35}\bby all forces\b", re.I)
_TOTAL = re.compile(r"\btotal\s+work\b", re.I)
# Gravity's own work, however the ask names its doer: "by gravity", "does gravity do", the
# possessive "gravity's work" and "the work gravity does". Unread, "find gravity's work" for a
# lift was the lift's +60 J, verified, for -60 J (QA, 2026-12-17).
_GRAVITY = re.compile(
    r"\b(?:by|of|due to|does)\s+(?:the\s+)?(?:force of\s+)?"
    r"(?:gravity|weight|gravitational\s+force)\b"
    r"|\bgravitational\s+work\b"
    r"|\b(?:gravity|weight)(?:'s|\u2019s)\s+(?:own\s+)?work\b"
    r"|\b(?:gravity|weight)\s+(?:does|did|do|has\s+done)\b",
    re.I,
)
_ACTOR = re.compile(r"\b(?:by|does|did)\s+(?!it\b|this\b)[a-z]", re.I)
_STEADY = re.compile(
    r"\b(?:at|with)\s+(?:a\s+)?(?:constant|steady|uniform)\s+(?:speed|velocity)\b"
    r"|\bwithout\s+(?:changing speed|accelerating)\b",
    re.I,
)
_NO_ACCELERATION = re.compile(r"\bwithout\s+(?:changing speed|accelerating)\b", re.I)
_OTHER_WORK = re.compile(r"\b(?:friction|air\s+resistance|drag|buoyancy|counterweight|spring)\b")
_UNSTEADY = re.compile(
    r"\b(?:not|never)\s+(?:moving\s+)?(?:at|with)\s+(?:a\s+)?"
    r"(?:constant|steady|uniform)\s+(?:speed|velocity)\b",
    re.I,
)
# Which way the body moves, read from the words that move it. "Lower" counts only as a verb with
# an object ("lowers the beam", "lower it"): "the lower deck" or "a lower shelf" is a place, not
# a motion. A bare "up" or "down" counts unless a phrasal verb owns it ("speeds up", "slows
# down", "upside down"), which says nothing about height.
_DOWN = re.compile(
    r"\blower(?:s|ed|ing)\b"
    r"|\blower\s+(?=(?:the|a|an|it|its|this|that|them|him|her|his|their|one|\d)\b)"
    r"|\bdescen(?:d|ds|ded|ding|t)\b|\bdownwards?\b|\bdownstairs\b|\bdownhill\b"
    r"|\b(?:fall|falls|fell|fallen|falling)\b|\b(?:drop|drops|dropped|dropping)\b"
    r"|\bdown\b",
    re.I,
)
_UP = re.compile(
    r"\blift(?:s|ed|ing)?\b|\brais(?:e|es|ed|ing)\b|\bupwards?\b|\bupstairs\b|\buphill\b"
    r"|\bclimb(?:s|ed|ing)?\b(?!\s+down)|\bascen(?:d|ds|ded|ding|t)\b"
    r"|\b(?:rise|rises|rose|risen|rising)\b"
    r"|\bup\b",
    re.I,
)
# Phrasal verbs whose "up" or "down" is no direction of travel.
_NOT_TRAVEL = re.compile(
    r"\b(?:speed|speeds|sped|speeding|slow|slows|slowed|slowing|calm|calms|calmed|break|breaks|"
    r"broke|broken|shut|shuts|count|counts|counted|cool|cools|cooled|settle|settles|settled|"
    r"warm|warms|warmed|end|ends|ended|set|sets|add|adds|added|sum|sums|summed|use|uses|used|"
    r"made|make|makes|show|shows|showed|catch|catches|caught|fill|fills|filled|"
    r"upside|line|lines|lined|wind|winds|wound|let|lets)\s+(?:up|down)\b",
    re.I,
)


def vertical_work_target(text: str) -> float | None:
    """The implicit projection for gravity, or zero for constant-speed net work."""
    ask = ask_clause(text) or ""
    if not _WORK.search(ask):
        return None
    if _NET.search(ask):
        return 0.0
    if _GRAVITY.search(ask):
        return -1.0
    if _TOTAL.search(ask) and not _ACTOR.search(ask):
        return 0.0
    return None


def _moves(pattern: re.Pattern[str], text: str) -> bool:
    return pattern.search(_NOT_TRAVEL.sub(" ", text)) is not None


# Leaving a height or landing: "thrown horizontally from a 20 m cliff", "rolls off the table",
# "by the time it hits the ground". A level launch from a height still falls that height.
_LEAVES_A_HEIGHT = re.compile(
    r"\bfrom\s+(?:the\s+top\s+of\s+)?(?:a|an|the)\s+(?:[\w.-]+\s+){0,3}?"
    r"(?:cliff|ledge|table|roof|tower|building|bridge|window|balcony|platform|wall)\b"
    r"|\brolls?\s+off\b|\b(?:hits?|reach(?:es)?|strikes?)\s+the\s+(?:ground|floor|water)\b"
    r"|\blands?\b",
    re.I,
)


def travels_vertically(text: str) -> bool:
    """The words move the body up or down: "lowers", "falls", "climbs", "up the stairs", or it
    leaves a height ("thrown horizontally from a cliff") or lands."""
    return _moves(_DOWN, text) or _moves(_UP, text) or _LEAVES_A_HEIGHT.search(text) is not None


def downward_displacement(text: str, _start: int, _end: int) -> bool:
    """The body moves down, and nothing says it moves up (both: `vertical_work_unread`)."""
    return _moves(_DOWN, text) and not _moves(_UP, text)


def vertical_work_unread(text: str) -> bool:
    ask = ask_clause(text) or ""
    target = vertical_work_target(text)
    if _moves(_DOWN, text) and _moves(_UP, text):
        return True
    if target == -1:
        return False
    changing = (
        _UNSTEADY.search(text) is not None
        or read_motion(_NO_ACCELERATION.sub("", text)).changes_speed
    )
    steady = not changing and _STEADY.search(text) is not None
    if target == 0:
        return not steady
    # An explicitly named lifting agent needs a supported energy balance.
    lower = text.lower()
    return (
        changing
        or any(not force_set_aside(lower, found) for found in _OTHER_WORK.finditer(lower))
        or ("against gravity" not in ask.lower() and _ACTOR.search(ask) is not None and not steady)
    )
