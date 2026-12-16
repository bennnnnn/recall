"""Identify whose work a vertical motion asks for."""

import re

from app.modules.physics.ask import ask_clause
from app.modules.physics.motion import read_motion

_WORK = re.compile(r"\bwork\b", re.IGNORECASE)
_NET = re.compile(r"\bnet\s+work\b|\bwork\b[^.?!]{0,35}\bby all forces\b", re.I)
_TOTAL = re.compile(r"\btotal\s+work\b", re.I)
_GRAVITY = re.compile(
    r"\b(?:by|of|due to|does)\s+(?:the\s+)?(?:force of\s+)?"
    r"(?:gravity|weight|gravitational\s+force)\b"
    r"|\bgravitational\s+work\b",
    re.I,
)
_ACTOR = re.compile(r"\b(?:by|does|did)\s+(?!it\b|this\b)[a-z]", re.I)
_STEADY = re.compile(
    r"\b(?:at|with)\s+(?:a\s+)?(?:constant|steady|uniform)\s+(?:speed|velocity)\b"
    r"|\bwithout\s+(?:changing speed|accelerating)\b",
    re.I,
)
_NO_ACCELERATION = re.compile(r"\bwithout\s+(?:changing speed|accelerating)\b", re.I)
_OTHER_WORK = re.compile(r"\b(?:friction|drag|buoyancy|counterweight|spring)\b", re.I)
_UNSTEADY = re.compile(
    r"\b(?:not|never)\s+(?:moving\s+)?(?:at|with)\s+(?:a\s+)?"
    r"(?:constant|steady|uniform)\s+(?:speed|velocity)\b",
    re.I,
)
_DOWN = re.compile(r"\b(?:lower(?:s|ed|ing)?|descend(?:s|ed|ing)?|downwards?)\b", re.I)
_UP = re.compile(r"\b(?:lift(?:s|ed|ing)?|rais(?:e|es|ed|ing)|upwards?)\b", re.I)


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


def downward_displacement(text: str, _start: int, _end: int) -> bool:
    return _DOWN.search(text) is not None and _UP.search(text) is None


def vertical_work_unread(text: str) -> bool:
    ask = ask_clause(text) or ""
    target = vertical_work_target(text)
    if _DOWN.search(text) and _UP.search(text):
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
    return (
        changing
        or _OTHER_WORK.search(text) is not None
        or ("against gravity" not in ask.lower() and _ACTOR.search(ask) is not None and not steady)
    )
