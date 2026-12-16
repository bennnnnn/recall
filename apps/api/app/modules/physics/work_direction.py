"""The angle between a work-producing force and the displacement or velocity."""

import math
import re

from app.modules.physics.extractors.angles import _stated_angle

_DIRECTIONS = (
    (180.0, re.compile(r"\bopposite\b|\bagainst (?:the )?(?:motion|displacement)\b")),
    (90.0, re.compile(r"\bperpendicular\b|\bat right angles?\b")),
    (0.0, re.compile(r"\bparallel\b|\bsame direction\b")),
)
_NEGATED = re.compile(r"\b(?:not|never|non)[ -]+(?:parallel|perpendicular|opposite)\b")


def direction_angle(text: str) -> float | None:
    """An unambiguous direction written in words, in degrees."""
    lower = text.lower()
    if _NEGATED.search(lower):
        return None
    angles = {angle for angle, pattern in _DIRECTIONS if pattern.search(lower)}
    return angles.pop() if len(angles) == 1 else None


def conflicting_work_direction(text: str) -> bool:
    """Contradictory or negated directions cannot become a parallel assumption."""
    lower = text.lower()
    if _NEGATED.search(lower):
        return True
    angles = {angle for angle, pattern in _DIRECTIONS if pattern.search(lower)}
    if len(angles) > 1:
        return True
    stated = _stated_angle(text)
    if stated is None or not angles:
        return False
    degrees = math.degrees(stated[0]) if stated[1] == "rad" else stated[0]
    return not math.isclose(degrees % 360, next(iter(angles)), abs_tol=1e-10)


def work_angle(text: str) -> tuple[float, str] | None:
    stated = _stated_angle(text)
    angle = direction_angle(text)
    return stated or (None if angle is None else (angle, "deg"))
