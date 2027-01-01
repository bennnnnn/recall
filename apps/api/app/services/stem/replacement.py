"""Whether a follow-up's value takes a given's place, or is an amount added or removed.

"What if the mass is 2 kg?" states the new mass; "what if it loses 2 kg?", "what if 2 kg is
removed?" and "with 2 kg taken off" do not, and the follow-up readers decline them.
"""

from __future__ import annotations

import re

# Only a measurement context can introduce an absolute value on its own.
# Complements of a noun or comparison ("a mass of ...", "equal to ...")
# describe that phrase, which can itself be a delta or another object.
MEASURE_LINK = r"(?:in|after|for|within|over|at|from|with)"
CHANGE_BEFORE = re.compile(r"\b(?:by|change of|rise of|increase of|drop of|fall of)[ \t]*$", re.I)

# A standalone value, assignment, measurement or an item in a list of replacements.
# The preceding verb cannot simply be discarded: a quantity acted on (a load
# acquired or removed, fuel consumed) need not be the resulting total.
_REPLACEMENT = re.compile(
    rf"(?:\A|[=:,]|\b(?:is|was|were|are|be|as|{MEASURE_LINK}"
    r"|if|about|try|instead|and|now|then|but|so|takes?|took|going)\b"
    r"|(?:it|she|he)'s|they're)\s*(?:a\s+|an\s+)?\Z",
    re.IGNORECASE,
)


# A value after one of these states a quantity outright; after any other opening it may be
# the thing acted on ("if 2 kg is removed", "with 2 kg taken off", "takes 2 kg off").
_ASSIGNS = re.compile(
    r"(?:[=:]|\b(?:is|was|were|are|be|as|in|after|for|within|over|at|from|going)\b"
    r"|(?:it|she|he)'s|they're)\s*(?:a\s+|an\s+)?\Z",
    re.IGNORECASE,
)
# What follows a value that stands alone: what it measures or, after an article, describes
# ("9 g of water", "a 6 ohm resistor"), then the end of its clause or the next phrase.
# Anything else is what happens to it.
_CLAUSE_END = (
    r"\s*(?:\Z|[.,;:!?)]|(?:instead|and|or|but|then|so|now|please|as|when|while|how|what|which"
    r"|where|with|at|for|from|to|over|after|within|in\s+\d)\b)"
)
_STANDS_ALONE = re.compile(rf"(?:\s+of\s+[^\W\d]+\b)?{_CLAUSE_END}", re.IGNORECASE)
_DESCRIBES = re.compile(rf"(?:\s+[^\W\d]+\b)?{_CLAUSE_END}", re.IGNORECASE)
_ARTICLE = re.compile(r"\ban?\s*\Z", re.IGNORECASE)


# "it weighs 10 kg", "it travels 200 m", "it had a mass of 10 kg": the value is the whole of
# what the verb measures, never an amount acted on. A fall is one only in a length.
_MEASURES = re.compile(
    r"\b(?:it|he|she|they)\s+(?:weigh(?:s|ed)?|travel(?:s|l?ed)?|cover(?:s|ed)?|reach(?:es|ed)?"
    r"|(?P<falls>falls?|fell)|(?:has|had)\s+an?\s+"
    r"(?:mass|weight|speed|velocity|height|length|radius|volume|charge)\s+of)\s+\Z",
    re.IGNORECASE,
)
_LENGTH = re.compile(r"\s*(?:[cmk]?m|ft|feet|met(?:er|re)s?)\b", re.IGNORECASE)
# "there is a 2 kg loss" names a thing of that size, which may be the change itself.
_THERE_IS_A = re.compile(r"\bthere(?:'s|\s+(?:is|was|were|are))\s+an?\s*\Z", re.IGNORECASE)
_THERE_IS = re.compile(r"\bthere(?:'s|\s+(?:is|was|were|are))\s*\Z", re.IGNORECASE)


def replacement_value(line: str, start: int, end: int, unit: str = "") -> bool:
    """The value at this position has an absolute binding in the follow-up; ``end`` is its
    number's, and ``unit`` the unit written after it."""
    prefix = line[:start]
    if CHANGE_BEFORE.search(prefix) is not None or _THERE_IS_A.search(prefix) is not None:
        return False
    measures = _MEASURES.search(prefix)
    if measures is None and _REPLACEMENT.search(prefix) is None:
        return False
    if measures is not None and measures["falls"] and not _LENGTH.match(line[end:] or unit):
        return False
    if measures is None and _ASSIGNS.search(prefix) and not _THERE_IS.search(prefix):
        return True
    rest = line[end:].lstrip(" \t-").removeprefix(unit)
    alone = _DESCRIBES if _ARTICLE.search(prefix) else _STANDS_ALONE
    return alone.match(rest) is not None
