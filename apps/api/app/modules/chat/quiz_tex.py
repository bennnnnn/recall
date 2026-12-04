"""A card's plain-text maths written as TeX for the step checker: a root sign as a root."""

from __future__ import annotations

import re

_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def tex_roots(maths: str) -> str:
    """A root sign as TeX's: "√392" is \\sqrt{392}, "√(2.0/50)" is \\sqrt{2.0/50}; a sign
    over anything else stays as written."""
    out, at = [], 0
    while (sign := maths.find("√", at)) >= 0:
        out.append(maths[at:sign])
        inside, after = _radicand(maths, sign + 1)
        out.append("√" if inside is None else f"\\sqrt{{{inside}}}")
        at = after
    out.append(maths[at:])
    return "".join(out)


def _radicand(maths: str, at: int) -> tuple[str | None, int]:
    """What a root sign at ``at - 1`` covers and where it ends: a bracket's inside, or a
    number; (None, at) for anything else."""
    if maths.startswith("(", at):
        close = _closing(maths, at)
        return (None, at) if close is None else (maths[at + 1 : close], close + 1)
    number = _NUMBER.match(maths, at)
    return (None, at) if number is None else (number[0], number.end())


def _closing(maths: str, opening: int) -> int | None:
    """The bracket closing the one at ``opening``, or None."""
    depth = 0
    for index in range(opening, len(maths)):
        depth += {"(": 1, ")": -1}.get(maths[index], 0)
        if depth == 0:
            return index
    return None
