"""Bind a one-dimensional signed motion plan to directions in the question."""

import re

from app.services.formal.problem import AverageMotion

_OPPOSITE = {
    "east": "west",
    "west": "east",
    "north": "south",
    "south": "north",
    "up": "down",
    "down": "up",
    "forward": "backward",
    "backward": "forward",
    "left": "right",
    "right": "left",
}
_NAMES = "|".join(_OPPOSITE)
_DIRECTION = re.compile(rf"\b({_NAMES}|back|backwards|forwards)\b")
_AXIS = re.compile(
    rf"\b(?:(?P<first>{_NAMES})\s+(?:(?:as|is)\s+)?positive"
    rf"|positive(?:\s+direction)?\s+(?:(?:is|as|toward)\s+)?(?P<last>{_NAMES}))\b"
)
_DIRECTION_ALIAS = {"back": "backward", "backwards": "backward", "forwards": "forward"}


def positive_axis(relation: AverageMotion, givens: dict[str, str], source: str) -> str:
    """Return the positive direction when every leg grounds a consistent signed axis."""
    axis = set()
    ungrounded = False
    for leg in relation.legs:
        directions = {
            _DIRECTION_ALIAS.get(direction, direction)
            for direction in _DIRECTION.findall(givens.get(leg.distance, ""))
        }
        if len(directions) != 1:
            ungrounded = True
            continue
        (direction,) = directions
        axis.add(direction if leg.sign == 1 else _OPPOSITE[direction])
    stated = {match["first"] or match["last"] for match in _AXIS.finditer(source)}
    if len(axis | stated) > 1:
        raise ValueError("motion leg signs conflict with the source directions")
    if ungrounded or not axis:
        return ""
    return next(iter(axis))
