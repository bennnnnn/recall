"""A value written twice on one line, its other form in brackets: "0.840 (84.0 percent)".

Read from the end once (``other_form``): a pattern led by ``.*\\d.*?`` and a run of blanks
tried each place in a long run of them, reading the rest of it each time (quadratic, the
regex scan of 2026-12-14).
"""

from __future__ import annotations

import re

_DIGIT = re.compile(r"\d")


def other_form(line: str) -> tuple[str, str] | None:
    """A line of one value and its other form in brackets, opened after a space: (the value,
    the bracket's words), as ``^(.*\\d.*?)(?:\\s|\\\\[ ,;])+\\(([^()]*\\d[^()]*)\\)\\s*$`` reads a
    line with no line break; else None.

    Read from the end once: the bracket is the line's last; the space before it is a run of
    blanks and TeX spaces that closes on it; the value ends after its last digit, at the
    first place such a run may open. The pattern tried each place in a long run of blanks,
    reading the rest of it each time (quadratic, the regex scan of 2026-12-14)."""
    text = line.rstrip()
    opening = text.rfind("(")
    other = text[opening + 1 : -1]
    if opening < 0 or not text.endswith(")") or ")" in other or not _DIGIT.search(other):
        return None
    starts = _space_starts(text, opening)
    if not starts:
        return None
    digit = next((at for at in range(starts[0] - 1, -1, -1) if _DIGIT.match(text, at)), -1)
    if digit < 0:
        return None
    end = min(start for start in starts if start > digit)
    return text[:end], other


def _space_starts(text: str, end: int) -> list[int]:
    """Each place a run of blanks and TeX spaces (``\\s`` or ``\\\\[ ,;]``) may open and close
    at ``end``, the latest first."""
    starts: list[int] = []
    # Whether a run may open one and two places after the one being read.
    next_one, next_two = True, False
    at = end - 1
    while at >= 0:
        tex_space = text[at] == "\\" and at + 1 < end and text[at + 1] in " ,;" and next_two
        opens = (text[at].isspace() and next_one) or tex_space
        if opens:
            starts.append(at)
        elif not next_one:
            break
        next_one, next_two = opens, next_one
        at -= 1
    return starts
