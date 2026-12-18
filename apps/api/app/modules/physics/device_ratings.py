"""A protective device's rating is no given of the law a question asks.

A fuse's or a circuit breaker's current rating says when it would cut the circuit, never a
current flowing: "a 2 H inductor carries 2 A through a 5 A fuse" was read with the 5 A as an
end of the change. The rating is read by its own words, however the sentence puts them ("a
13 A fuse", "a fuse rated at 5 A", "fused at 3 A", "a 30 A circuit breaker", "the fuse's
rating is 13 A"), and set aside, unless the question asks about the device itself ("Will the
fuse blow?", "Which fuse should be fitted?") or the limit it sets ("the maximum power it can
safely draw").
"""

from __future__ import annotations

import re

from app.modules.physics.extractors.unit_patterns import AMP_PATTERN, NUMBER

_DEVICE = r"(?:fuses?|(?:circuit[\s-]+)?breakers?|mcbs?|rcds?|cut-?outs?)"
_CURRENT = rf"{NUMBER}\s*(?:[mkµμ]?(?:{AMP_PATTERN}))(?![\w/])"
# One word may stand between a rating and its device ("a 13 A cartridge fuse"), never one
# that joins a current to a device it flows through ("2 A through fuse F1", review of #3114).
_JOINING = r"(?:through|via|in|into|across|to|from|by|with|past|over|and|or|of|for|at|the|a|an)"
_RATING = re.compile(
    # "a 13 A fuse", "a 30 A circuit breaker", "a 13 A cartridge fuse"
    rf"(?<![\w.]){_CURRENT}\s+(?=(?:(?!{_JOINING}\b)[\w-]+\s+)?{_DEVICE}\b)"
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
# The question asks about the device: whether it blows or trips, which one to fit, or the
# circuit's limit it sets ("the maximum power it can safely draw", review of #3114).
_ASKS_OF_IT = re.compile(
    r"\b(?:blows?|blown|melts?|trips?|tripped)\b"
    rf"|\b(?:choose|select|suggest|recommend|pick)\b[^.?!]{{0,40}}\b{_DEVICE}\b"
    r"|\b(?:maximum|max|greatest|largest|limit|threshold|safe|safely)\b",
    re.IGNORECASE,
)
# A question that asks of the device names it with what it would ask: whether it suits or
# which one ("Is a 13 A fuse suitable for a 2.2 kW kettle?", "Which fuse should be fitted?").
_DEVICE_IN_QUESTION = re.compile(rf"\b{_DEVICE}\b", re.IGNORECASE)
_ASKS_WHICH = re.compile(
    r"\b(?:suitable|suit|appropriate|correct|right|enough|fitted|fit|use|used|which|rating"
    r"|size|value)\b",
    re.IGNORECASE,
)
# Sentences end at a stop followed by a blank or the end: "2.2 kW" is one sentence.
_SENTENCE_END = re.compile(r"(?<=[.?!])\s+")


def _asks_of_it(text: str) -> bool:
    if _ASKS_OF_IT.search(text):
        return True
    return any(
        sentence.rstrip().endswith("?")
        and _DEVICE_IN_QUESTION.search(sentence) is not None
        and _ASKS_WHICH.search(sentence) is not None
        for sentence in _SENTENCE_END.split(text)
    )


def without_device_ratings(text: str) -> str:
    """``text`` with each fuse or breaker rating set aside, unless the question asks about it."""
    if _asks_of_it(text):
        return text
    return _RATING.sub(lambda match: match["rated"] or match["fused"] or match["owner"] or "", text)
