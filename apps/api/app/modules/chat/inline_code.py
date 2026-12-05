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


def _paragraph_end(text: str, start: int) -> int:
    """Where the inline content holding ``start`` ends.

    The line's end in a heading or table row; otherwise the first blank line, or line
    opening a list item, heading or table row: markdown-it reads each of those as
    its own block, so no code span crosses into one.
    """
    line_end = text.find("\n", start)
    if _ONE_LINE_BLOCK.match(text, _line_text_start(text, text.rfind("\n", 0, start) + 1)):
        return len(text) if line_end < 0 else line_end
    newline = line_end
    while newline >= 0:
        following = _line_text_start(text, newline + 1)
        if text.startswith("\n", following) or _BLOCK_START.match(text, following):
            return newline
        newline = text.find("\n", newline + 1)
    return len(text)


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
    stop = _paragraph_end(text, opener_end)
    tick = text.find("`", opener_end)
    while 0 <= tick < stop:
        run_end = tick + 1
        while run_end < len(text) and text[run_end] == "`":
            run_end += 1
        if run_end - tick == length:
            return run_end
        tick = text.find("`", run_end)
    return None


def code_span_opens_within(text: str, start: int, stop: int) -> bool:
    """True when a complete code span opens anywhere in ``[start, stop)``."""
    tick = text.find("`", start)
    while 0 <= tick < stop:
        if read_inline_code_span(text, tick) is not None:
            return True
        tick = text.find("`", tick + 1)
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
