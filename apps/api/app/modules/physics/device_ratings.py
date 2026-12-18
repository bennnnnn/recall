"""A protective device's rating is no given of the law a question asks.

A fuse's or a circuit breaker's current rating says when it would cut the circuit, never a
current flowing: "a 2 H inductor carries 2 A through a 5 A fuse" was read with the 5 A as an
end of the change. The rating is read by its own words, however the sentence puts them ("a
13 A fuse", "a fuse rated at 5 A", "fused at 3 A", "a 30 A circuit breaker", "the fuse's
rating is 13 A"), and set aside, unless the question asks about the device itself ("Will the
fuse blow?", "Which fuse should be fitted?").
"""

from __future__ import annotations

import re

from app.modules.physics.extractors.unit_patterns import AMP_PATTERN, NUMBER

_DEVICE = r"(?:fuses?|(?:circuit[\s-]+)?breakers?|mcbs?|rcds?|cut-?outs?)"
_CURRENT = rf"{NUMBER}\s*(?:[mkµμ]?(?:{AMP_PATTERN}))(?![\w/])"
_RATING = re.compile(
    # "a 13 A fuse", "a 30 A circuit breaker"
    rf"(?<![\w.]){_CURRENT}\s+(?=(?:[\w-]+\s+)?{_DEVICE}\b)"
    # "a fuse rated at 5 A", "the breaker, rated to 30 A"
    rf"|(?P<rated>\b{_DEVICE}),?\s+(?:(?:is|was|that\s+is|which\s+is)\s+)?"
    rf"(?:rated|set)\s+(?:(?:at|to|for)\s+)?{_CURRENT}"
    # "fused at 3 A"
    rf"|(?P<fused>\bfused)\s+(?:at\s+)?{_CURRENT}"
    # "the fuse's rating is 13 A", "a fuse with a rating of 5 A"
    rf"|(?P<owner>\b{_DEVICE}(?:['\u2019]s)?)\s+(?:with\s+)?(?:a\s+|its\s+)?"
    rf"(?:current\s+)?rating\s+(?:is\s+|of\s+)?{_CURRENT}",
    re.IGNORECASE,
)
# The question asks about the device: whether it blows or trips, or a question or an order
# that names it ("Which fuse should be fitted?", "Choose a suitable fuse").
_ASKS_OF_IT = re.compile(
    r"\b(?:blows?|blown|melts?|trips?|tripped)\b"
    rf"|(?:^|[.?!]\s+)[^.?!]*\b{_DEVICE}\b[^.?!]*\?"
    rf"|\b(?:choose|select|suggest|recommend|pick)\b[^.?!]{{0,40}}\b{_DEVICE}\b",
    re.IGNORECASE,
)


def without_device_ratings(text: str) -> str:
    """``text`` with each fuse or breaker rating set aside, unless the question asks about it."""
    if _ASKS_OF_IT.search(text):
        return text
    return _RATING.sub(lambda match: match["rated"] or match["fused"] or match["owner"] or "", text)
