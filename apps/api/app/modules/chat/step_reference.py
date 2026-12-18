"""Which reply "explain step 3" means, held to the chat: a step a reply numbers.

The live STEM round (2026-12-17, maths #34): "explain step 3", right after a reply that
completed the square in lines of working and numbered no step, explained the standard
deviation from two turns before, whose working numbered none either. The read named a reply
the line could not mean. So a step the line names by number is held to the reply the read
named only when that reply numbers it; otherwise it is the last reply's: its step of that
number when it numbers one, else its line of working of that number (the third line of
"Solution"), which is what a learner counts. Pure: no IO.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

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
    """``text`` numbers a step ``number``: a line opening "3.", "3)", "**3. …" or "Step 3"."""
    return (
        re.search(
            rf"^\s*(?:[#>*_-]+\s*)*(?:step\s+{number}\b|{number}[.)](?!\d))",
            text,
            re.IGNORECASE | re.MULTILINE,
        )
        is not None
    )


def working_line(text: str, number: int) -> str | None:
    """The ``number``-th line of working (a line with "="), counted from the working's heading
    when the reply has one, or None when it has fewer."""
    heading = _WORKING_HEADING.search(text)
    working = without_fences(text[heading.end() if heading else 0 :])
    lines = [line.strip() for line in working.splitlines() if "=" in line]
    return lines[number - 1] if 0 < number <= len(lines) else None


def held_step(
    exchanges: Sequence[tuple[str, str]], index: int, part: str | None
) -> tuple[int, str | None] | None:
    """Where a numbered step the read placed at ``exchanges[index]`` is: None when that message
    numbers it (or the part names no step); else the last reply's index, and the line of
    working the step means when the last reply numbers no such step."""
    number = step_number(part)
    if number is None or numbers_step(exchanges[index][1], number):
        return None
    last = next(
        (at for at in range(len(exchanges) - 1, -1, -1) if exchanges[at][0] == "assistant"), None
    )
    if last is None:
        return None
    text = exchanges[last][1]
    return last, None if numbers_step(text, number) else working_line(text, number)
