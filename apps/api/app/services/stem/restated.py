"""Whether what follows an answer's values says them again: a line restating them, or an
answer card holding them. Read by ``answer_fence`` when it cards a section's values."""

from __future__ import annotations

import re

from app.services.text.md_fence_scan import read_fence_marker

# "x = 3", "$y_1 = -1.5$", "**P = 14**": a name and the number it is.
_NAMED_NUMBER = re.compile(r"([A-Za-z][A-Za-z0-9_{}]*)\s*=\s*(-?\d+(?:\.\d+)?)(?![\d.])")


def _named_numbers(text: str) -> set[tuple[str, str]]:
    plain = re.sub(r"[$*\\]|\s+", " ", text)
    return {(name, number) for name, number in _NAMED_NUMBER.findall(plain)}


def restates_values(line: str, values: list[tuple[int, str]]) -> bool:
    """A line that names two or more values and says them again: each one above it already
    ("**x = 3** and **y = 1**" under "$x = 3$" and "$y = 1$"), or, written in words, one
    above it and others no value above names ("x = 3 and y = 1" under part (b)'s "$y = 1$").
    A line that adds a value of a name above ("$x = 2$ or $x = -2$" under "$x = 2$") or is all
    maths ("$x = 3, y = 1$") is the answer itself."""
    said = _named_numbers(line)
    above = set().union(*(_named_numbers(value) for _, value in values))
    if len(said) < 2 or not said & above:
        return False
    if said <= above:
        return True
    named_above = {name for name, _ in above}
    added = {name for name, _ in said - above}
    return not added & named_above and "$" not in line and "\\(" not in line


_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def card_holds(lines: list[str], opener: int, values: list[tuple[int, str]]) -> bool:
    """Whether the answer card opening at ``opener`` holds the values above it: none above,
    or one of their numbers in it. A card of something else (a remark set as a sentence card,
    "i = 1 because sugar is no electrolyte") leaves 0.93 °C above it to be carded, never a
    loose line (chemistry round, 2026-12-18)."""
    if not values:
        return True
    body: list[str] = []
    for line in lines[opener + 1 :]:
        if read_fence_marker(line) is not None:
            break  # the card's closer
        body.append(line)
    above = {float(n) for _, value in values for n in _NUMBER.findall(value)}
    held = {float(n) for n in _NUMBER.findall("\n".join(body))}
    return not above or bool(above & held)
