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
# A sign convention the question states: "take up positive", "upward as positive", "with east
# positive", "east-positive", "the downward direction is taken as positive", "the positive
# direction is to the right", "down as negative" (up is then positive).
_AXIS = re.compile(
    rf"\b(?:(?P<first>{_NAMES})(?:wards?)?(?:\s+direction)?[\s-]+(?:(?:as|is|be|being|to\s+be)"
    rf"\s+)?(?:(?:taken|considered|chosen|defined)\s+(?:as\s+|to\s+be\s+)?)?(?:the\s+)?"
    rf"(?P<sign>positive|negative)"
    rf"|positive(?:\s+direction)?\s+(?:(?:is|as|toward|towards)\s+)?(?:(?:to\s+)?the\s+)?"
    rf"(?P<last>{_NAMES})(?:wards?)?)\b",
    re.IGNORECASE,
)
_DIRECTION_ALIAS = {"back": "backward", "backwards": "backward", "forwards": "forward"}


def without_axis(source: str) -> str:
    """The source with each stated sign convention cut out, for a reader that signs the
    directions it reads by its own (east, right, up positive) and leaves the stated one to
    the check that holds a reading to it (``unread._against_the_stated_axis``)."""
    return _AXIS.sub(" ", source)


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
    stated = stated_positive(source)
    if len(axis | stated) > 1:
        raise ValueError("motion leg signs conflict with the source directions")
    if ungrounded or not axis:
        return _quoted_directions(relation, givens)
    return next(iter(axis)), 1


def stated_positive(source: str) -> set[str]:
    """The directions the question takes as positive (``_AXIS``): "take down as negative"
    takes up."""
    found = set()
    for match in _AXIS.finditer(source):
        named = (match["first"] or match["last"]).lower()
        found.add(_OPPOSITE[named] if (match["sign"] or "").lower() == "negative" else named)
    return found
