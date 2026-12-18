"""Which reply "explain step 3" means, held to the chat: a step a reply numbers.

The live STEM round (2026-12-17, maths #34): "explain step 3", right after a reply that
completed the square in lines of working and numbered no step, explained the standard
deviation from two turns before, whose working numbered none either. The read named a reply
the line could not mean. So a step the line names by number is held to the reply the read
named only when that reply numbers it; otherwise it is the last reply's when that one numbers
the step or has a line of working of that number (the third line of "Solution"), which is
what a learner counts; else the named reply's own line of working. Pure: no IO.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.services.stem.question_parts import PART_NAMES, named_label, part_named
from app.services.text.md_fence_scan import without_fences

# "step 3", "Step 3", "the 3rd step".
_STEP = re.compile(r"\bstep\s*(\d{1,2})\b|\b(\d{1,2})(?:st|nd|rd|th)\s+step\b", re.IGNORECASE)
# A heading the working starts under: "**Solution**", "## Working".
_WORKING_HEADING = re.compile(
    r"^\s*(?:#{1,6}\s*)?\**\s*(?:solution|working|steps?)\b", re.IGNORECASE | re.MULTILINE
)


def step_number(part: str | None) -> int | None:
    """The step a part names by number ("step 3": 3), or None."""
    found = _STEP.search(part or "")
    if found is None:
        return None
    return int(found.group(1) or found.group(2))


def numbers_step(text: str, number: int) -> bool:
    """``text`` numbers a step ``number``: a line opening "3.", "3)", "(3)", "**3. …" or
    "Step 3"."""
    return (
        re.search(
            rf"^\s*(?:[#>*_-]+\s*)*(?:step\s+{number}\b|\(?{number}[.)](?!\d))",
            text,
            re.IGNORECASE | re.MULTILINE,
        )
        is not None
    )


# A setext heading's rule ("=====") is no line of working.
_RULE = re.compile(r"=+")


def working_line(text: str, number: int) -> str | None:
    """The ``number``-th line of working (a line with "="), counted from the working's heading
    when the reply has one, or None when it has fewer. Code is no working."""
    plain = without_fences(text)
    heading = _WORKING_HEADING.search(plain)
    working = plain[heading.end() if heading else 0 :]
    lines = [line.strip() for line in working.splitlines() if "=" in line]
    lines = [line for line in lines if _RULE.fullmatch(line) is None]
    return lines[number - 1] if 0 < number <= len(lines) else None


# A part label anywhere beside the step: "part b", "(b)" ("step 2 of part b", "step 2 in (b)").
_PART_LABEL = re.compile(rf"\bpart\s*\(?({PART_NAMES})\)?(?![a-z])|\(({PART_NAMES})\)", re.I)


def _label(part: str) -> str | None:
    """The labelled part a step is named in ("part b step 2", "step 2 of part b", "step 2 in
    (b)": "b"), or None."""
    rest = _STEP.sub(" ", part)
    found = _PART_LABEL.search(rest)
    if found is not None:
        return (found.group(1) or found.group(2)).lower()
    return named_label(rest.strip(" ,.:?"))


def held_step(
    exchanges: Sequence[tuple[str, str]], index: int, part: str | None
) -> tuple[int, str | None] | None:
    """Where a numbered step the read placed at ``exchanges[index]`` is, and the line of
    working it means: None when that message numbers it, is the user's own (their working,
    in their words) or the part names no step. A step in a labelled part ("part b step 2")
    is that part's line, or none. Otherwise the last reply's, when it numbers the step or has
    that line of working; else the named reply's own line of working, when it has one (a
    reply in between with no working, "J is the joule", takes no step: review of #3117)."""
    number = step_number(part)
    if number is None:
        return None
    role, text = exchanges[index]
    if role != "assistant" or numbers_step(text, number):
        return None
    label = _label(part or "")
    if label is not None:
        words = part_named(text, label)
        line = working_line(words, number) if words else None
        return None if line is None else (index, line)
    last = next(
        (at for at in range(len(exchanges) - 1, -1, -1) if exchanges[at][0] == "assistant"), None
    )
    if last is not None and last != index:
        latest = exchanges[last][1]
        if numbers_step(latest, number):
            return last, None
        line = working_line(latest, number)
        if line is not None:
            return last, line
    own = working_line(text, number)
    return None if own is None else (index, own)
