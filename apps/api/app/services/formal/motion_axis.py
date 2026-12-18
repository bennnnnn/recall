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
# A sign convention the question states, said as one: a convention word before the direction
# ("take up positive", "with east positive", "taking down as negative", "let right be
# positive"), a link after it ("upward is positive", "the downward direction is taken as
# positive", "east-positive"), or the positive direction named ("the positive direction is to
# the right", "+ direction is up"). Never a question about a sign: "is the velocity on the way
# down positive or negative?" states nothing.
_CONVENTION = (
    r"(?:take|takes|taking|taken|with|let|choose|choosing|chosen|assume|assuming|define"
    r"|defining|consider|considering|use|using|call|calling)\s+(?:the\s+)?"
)
_LINK = (
    r"(?:\s+direction)?(?:-|\s+(?:(?:is|be|being|to\s+be)\s+)?(?:as\s+)?"
    r"(?:(?:taken|considered|chosen|defined)\s+(?:as\s+|to\s+be\s+)?)?(?:the\s+)?)"
)
_AXIS = re.compile(
    rf"(?:\b{_CONVENTION}(?P<first>{_NAMES})(?:wards?)?(?:\s+direction)?[\s-]+"
    rf"(?:(?:as|is|be|being|to\s+be)\s+)?(?:the\s+)?(?P<sign>positive|negative)"
    rf"|\b(?P<linked>{_NAMES})(?:wards?)?(?=(?:\s+direction)?(?:-|\s+(?:is|be|being|as|to\s+be"
    rf"|taken|considered|chosen|defined)\b)){_LINK}(?P<linked_sign>positive|negative)"
    rf"|(?:\bpositive|\+)(?:\s+direction)?\s+(?:(?:is|as|toward|towards)\s+)?"
    rf"(?:(?:to\s+)?the\s+)?(?P<last>{_NAMES})(?:wards?)?)\b"
    r"(?!\s+or\s+(?:positive|negative)\b)",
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
        named = (match["first"] or match["linked"] or match["last"]).lower()
        sign = (match["sign"] or match["linked_sign"] or "").lower()
        found.add(_OPPOSITE[named] if sign == "negative" else named)
    return found
