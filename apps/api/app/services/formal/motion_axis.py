"""Bind a one-dimensional signed motion plan to directions in the question."""

import re

from app.services.formal.evidence import fold_evidence, number_tokens, quote_pattern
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


_LOCAL_DIRECTION = re.compile(r"[^\W\d_]+(?:[ \u2019'\-][^\W\d_]+)*")


def _quoted_directions(relation: AverageMotion, givens: dict[str, str]) -> tuple[str, int]:
    """Use positive-axis wording quoted from each leg, in the learner's language."""
    labels: dict[str, int] = {}
    for leg in relation.legs:
        label = fold_evidence(leg.direction_quote)
        quote = givens.get(leg.distance, "")
        numbers = number_tokens(quote)
        if not _LOCAL_DIRECTION.fullmatch(label) or len(numbers) != 1:
            return "", 1
        # A direction follows the distance measure. Require its unit or unit wording between
        # the numeric source span and the direction quote.
        match = quote_pattern(label).search(quote, numbers[0].end())
        if match is None or not any(c.isalpha() for c in quote[numbers[0].end() : match.start()]):
            return "", 1
        if labels.setdefault(label, leg.sign) != leg.sign:
            raise ValueError("the same source direction cannot have opposite signs")
    return next(
        ((label, sign) for label, sign in labels.items() if sign == 1), next(iter(labels.items()))
    )


def motion_axis(relation: AverageMotion, givens: dict[str, str], source: str) -> tuple[str, int]:
    """Return a named direction and its sign when the legs ground the axis."""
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
        return _quoted_directions(relation, givens)
    return next(iter(axis)), 1
