# ruff: noqa: RUF002 -- the docstring quotes working as cards write it.
"""A card kept against the server's reading only on a line of arithmetic that works its key out.

Against a solver that reaches another option, a card stands on its own working only when a
right line of arithmetic, from the question's numbers or the working's earlier results, comes
to its key (``quiz_hold.judged``): "T = 2π × 0.1 = 0.628 s" works from a 0.1 nothing gave (the
period of 0.2 kg on 80 N/m is 0.314 s). A side of the same line from known numbers grounds the
side after it when the two have one value, to the places the later one writes its numbers
("2π√(2.0/9.8) = 2π(0.4518) = 2.839 s": 0.4518 is √(2.0/9.8) rounded).
"""

from __future__ import annotations

import re
from typing import Any

from app.modules.chat.quiz_arithmetic import last_arithmetic
from app.modules.chat.quiz_values import read_value
from app.modules.chat.quiz_working import checkable, numbers_in, writes
from app.modules.chat.worked.tex_arithmetic import evaluate, plain_arithmetic
from app.modules.chat.worked.working_numbers import rounds_to

# A whole number this small in a line of arithmetic is a formula's own (2 in 2π, ½'s 2).
_CONSTANT = 12
# Standard constants a card may use unstated: g as 9.8 or 9.81 m/s².
_STANDARD = frozenset({9.8, 9.81})
# A side and the side after it are one value when they agree this closely: the later one's
# intermediate written rounded (0.4518 for 0.45175…).
_ROUNDED = 5e-4
_RELATION = re.compile(r"=|≈|\\approx")


def checked_to(card: dict[str, Any], index: int, working: str) -> bool:
    """A line of arithmetic in the ``working``, right and from known numbers, comes to option
    ``index``'s value (the module docstring)."""
    options, question = card.get("options"), card.get("question")
    if not isinstance(options, list) or not 0 <= index < len(options):
        return False
    text = checkable(working)
    found = last_arithmetic(text)
    option = read_value(str(options[index]))
    if found is None or option is None or len(option.numbers) != 1:
        return False
    value, stated, left, start = found
    if not rounds_to(value, stated, noise=1e-12) or not writes(float(stated), option):
        return False
    given = numbers_in(question if isinstance(question, str) else "")
    known = set(given) | set(numbers_in(text[:start])) | _STANDARD  # and the lines before it
    line = text.replace("$", " ")[start:]
    for side in _RELATION.split(line[: max(line.rfind(left), 0)]):
        plain = plain_arithmetic(side.strip()) if side.strip() else None
        worked = evaluate(plain) if plain is not None else None
        if worked is not None and _grounded(side, known) and _one_value(worked, value):
            known |= set(numbers_in(left))
    return _grounded(left, known)


def _grounded(text: str, known: set[float]) -> bool:
    """Each number ``text`` writes is known, or a formula's own small whole number."""
    return all(n in known or (n.is_integer() and abs(n) <= _CONSTANT) for n in numbers_in(text))


def _one_value(one: float, two: float) -> bool:
    return abs(one - two) <= _ROUNDED * max(abs(one), abs(two), 1e-12)
