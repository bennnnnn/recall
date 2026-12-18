"""Which way a force a question states on a bar points, by its words (``beam``).

"50 N acts downwards at A, 80 N acts upwards at B": each value's direction is the word of its
own clause, else the nearest in its sentence. A weight needs none ("a 500 N person stands 1 m
from the left end" is down); a force someone applies ("a man lifts the right end with a force
of 100 N") has only the direction its words write.
"""

from __future__ import annotations

import re

# A direction a sentence gives a force: up or down, as a bar's forces are.
_DIRECTION = re.compile(r"\b(?:up|upward|upwards|down|downward|downwards)\b", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.;?!](?!\d)")
# A force's own part of its clause: up to a stop, a comma or an "and" between two forces.
PART_STOP = re.compile(r"[.;?!,](?!\d)|\band\b", re.IGNORECASE)


def part_of(text: str, start: int, end: int) -> tuple[int, int]:
    """Where the value between ``start`` and ``end`` has its own part of its sentence: up to a
    stop, a comma or an "and" (``PART_STOP``)."""
    begin = max((m.end() for m in PART_STOP.finditer(text, 0, start)), default=0)
    stop = PART_STOP.search(text, end)
    return begin, stop.start() if stop else len(text)


# A weight, down by its nature, said with no direction: "a beam weighing 200 N", "a 500 N
# person stands 1 m from the left end", "a 300 N load hangs at B".
_A_WEIGHT = re.compile(
    r"\bweigh\w*|\bweight\b|\b(?:person|man|woman|boy|girl|child|load|crate|box|block|painter)\b"
    r"|\b(?:stands?|standing|sits?|sitting|placed|hung|hangs?|hanging)\b",
    re.IGNORECASE,
)


# A force someone applies, whose direction only its words give: "a man lifts the right end
# with a force of 100 N" is no weight, whoever applies it (review of #3125).
_APPLIED = re.compile(r"\b(?:lift|pull|push|hold|held|rais|appl|press|exert)\w*", re.IGNORECASE)


def direction(text: str, start: int, end: int) -> bool | None:
    """Up (True) or down (False) as the value's sentence says it, else down for a weight the
    value's own part names; None when neither says, or the part applies the force (a lift, a
    push, a pull) with no direction written."""
    said = said_direction(text, start, end)
    if said is not None:
        return said
    begin, finish = part_of(text, start, end)
    if _APPLIED.search(text, begin, finish):
        return None
    return False if _A_WEIGHT.search(text, begin, finish) else None


def said_direction(text: str, start: int, end: int) -> bool | None:
    """Up (True) or down (False): the direction word of the value's own clause ("50 N acts
    downwards at A, 80 N acts upwards at B": each between its commas), else the nearest in
    its sentence; None when its sentence gives none."""
    for stops in (PART_STOP, _SENTENCE_END):
        begin = max((m.end() for m in stops.finditer(text, 0, start)), default=0)
        stop = stops.search(text, end)
        finish = stop.start() if stop else len(text)
        words = list(_DIRECTION.finditer(text, begin, finish))
        if words:
            nearest = min(words, key=lambda m: min(abs(m.start() - end), abs(start - m.end())))
            return nearest.group().lower().startswith("up")
    return None
