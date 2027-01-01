"""The angle between a work-producing force and the displacement or velocity."""

import math
import re

from app.modules.physics.extractors.angles import _stated_angle

_REFERENCE = (
    r"(?:the |its |a )?(?:direction of (?:the )?)?(?:motion|displacement|velocity|movement)\b"
)
_LINK = rf"\s+(?:to|with)\s+{_REFERENCE}"
_CONFLICT = r"(?=\s+(?:and|or)\s+(?:opposite|perpendicular|parallel)\b)"
_DIRECTIONS = (
    (
        180.0,
        re.compile(
            rf"\bopposite(?: direction)?(?:{_LINK}|{_CONFLICT})|\bagainst\s+{_REFERENCE}"
            r"|\banti[- ]?parallel\b"
            rf"|\bopposite\s+{_REFERENCE}"
            rf"|\bopposite\s+the direction of (?:the )?{_REFERENCE}|(?<=acts )opposite(?= at )"
        ),
    ),
    (90.0, re.compile(rf"\b(?:perpendicular|at right angles?)(?:{_LINK}|{_CONFLICT})")),
    (
        0.0,
        re.compile(
            rf"(?<!anti[- ])\bparallel(?:{_LINK}|{_CONFLICT})|\bsame direction\b"
            r"|\bin the direction of (?:the )?motion\b"
        ),
    ),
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
    direction = next(iter(angles))
    period = 180 if direction == 90 else 360
    return not math.isclose(degrees % period, direction, abs_tol=1e-10)


def work_angle(text: str) -> tuple[float, str] | None:
    stated = _stated_angle(text)
    angle = direction_angle(text)
    return stated or (None if angle is None else (angle, "deg"))


def relative_to_motion(after_angle: str) -> bool:
    """Whether a numeric angle explicitly uses motion as its reference."""
    return re.match(_LINK, after_angle, re.I) is not None
