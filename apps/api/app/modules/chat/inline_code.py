"""CommonMark inline code spans, as markdown-it reads them.

A code span binds tighter than anything else on the line: the phone's
markdown-it cuts it out before any ``$...$`` maths is read. Every
string-level pass that pairs dollars must agree, or it pairs a ``$`` with a
dollar on the far side of a code span and rewrites the code between them.
Mirrors apps/mobile/lib/markdown/inlineCode.ts.
"""

from __future__ import annotations

import re


def escaped_at(text: str, at: int) -> bool:
    """True when an odd run of backslashes escapes ``text[at]``."""
    slashes = 0
    index = at - 1
    while index >= 0 and text[index] == "\\":
        slashes += 1
        index -= 1
    return slashes % 2 == 1


# A line that opens a block of its own: a list item, a heading or a table row.
_BLOCK_START = re.compile(r"[-*+][ \t]|[0-9]{1,9}[.)][ \t]|#{1,6}(?:[ \t\n]|\Z)|\|")
# A block that is one line only: a heading or a table row.
_ONE_LINE_BLOCK = re.compile(r"#{1,6}(?:[ \t\n]|\Z)|\|")


def _line_text_start(text: str, at: int) -> int:
    """The first index at or after ``at`` that is not a space or tab: where a line's text starts."""
    while at < len(text) and text[at] in " \t":
        at += 1
    return at


def _ends_paragraph(text: str, newline: int) -> bool:
    """True when the line after ``newline`` starts a block of its own: it is blank, or opens
    a list item, heading or table row. markdown-it reads each of those as its own block, so
    no code span crosses into one."""
    following = _line_text_start(text, newline + 1)
    return text.startswith("\n", following) or _BLOCK_START.match(text, following) is not None


def read_inline_code_span(text: str, start: int) -> int | None:
    """End (exclusive) of the complete code span whose backtick run starts at ``start``."""
    if start >= len(text) or text[start] != "`":
        return None
    if (start > 0 and text[start - 1] == "`") or escaped_at(text, start):
        return None
    opener_end = start + 1
    while opener_end < len(text) and text[opener_end] == "`":
        opener_end += 1
    length = opener_end - start
    # A span ends with its paragraph, and a heading or table row is a paragraph of one line.
    # Only the line breaks before the backtick in question are read: reading where the
    # paragraph ends for every opener walked the rest of it each time, so a long line or
    # paragraph of backticks took the square of its length.
    one_line: bool | None = None
    crossed = opener_end
    tick = text.find("`", opener_end)
    while tick >= 0:
        newline = text.find("\n", crossed, tick)
        while newline >= 0:
            if one_line is None:
                line_start = _line_text_start(text, text.rfind("\n", 0, opener_end) + 1)
                one_line = _ONE_LINE_BLOCK.match(text, line_start) is not None
            if one_line or _ends_paragraph(text, newline):
                return None
            newline = text.find("\n", newline + 1, tick)
        crossed = tick
        run_end = tick + 1
        while run_end < len(text) and text[run_end] == "`":
            run_end += 1
        if run_end - tick == length:
            return run_end
        tick = text.find("`", run_end)
    return None


def code_span_opens_within(text: str, start: int, stop: int) -> bool:
    """True when a complete code span opens anywhere in ``[start, stop)``. The search ends
    at ``stop``: run to the end of the text, a line of formulas and no code read the rest
    of the line once a dollar."""
    tick = text.find("`", start, stop)
    while tick >= 0:
        if read_inline_code_span(text, tick) is not None:
            return True
        tick = text.find("`", tick + 1, stop)
    return False


# A ratio, read whole: numbers joined by colons and nothing else ("9: 12: 15", "3 : 4").
_RATIO = re.compile(r"\d[\d,.]*+(?:\s*+:\s*+\d[\d,.]*+)++")


def is_ratio(body: str) -> bool:
    """``$9: 12: 15$`` is a ratio, maths read whole; "$60: 3 of us" is a price and words
    (2026-11-13: a ratio read as the price "$9:" left its dollars on screen)."""
    return _RATIO.fullmatch(body.strip()) is not None


def is_bare_number(body: str, following: str) -> bool:
    """``$2$`` is one number; "$5 and $10" are two prices and "$5$10" is not one."""
    stripped = body.strip()
    if not stripped or not stripped[0].isdigit() or following[:1].isdigit():
        return False
    whole, _, fraction = stripped.partition(".")
    return all(c.isdigit() or c == "," for c in whole) and (fraction == "" or fraction.isdigit())
