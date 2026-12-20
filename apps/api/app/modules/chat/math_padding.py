"""Inline maths written with a space inside its dollars: "$2x $", "$ x$".

A reply on 2026-11-06 said "one factor starts with $2x $ and the other with $ x$". A
renderer that follows pandoc's rule (no space after the opening dollar, none before the
closing one) shows those as text with stray dollars. Only a span the phone draws as maths
is trimmed: its pairing is read here as ``apps/mobile/lib/markdown/inlineMath.ts`` reads
it (``services/text/inline_maths``), so a price ("$5 and $10", "$38.40 = $ 19.20") and prose
between two dollars stay as written. Code, fences, display maths and quotes are left alone.
"""

from __future__ import annotations

from app.modules.chat.markdown_regions import leave_prose_line, map_prose_outside_fences
from app.services.text.inline_code import read_inline_code_span
from app.services.text.inline_maths import maths_pairs, maths_span_end


def without_math_padding(text: str) -> str:
    """The reply with each padded inline ``$…$`` maths span trimmed to its maths."""
    if "$" not in text:
        return text
    return map_prose_outside_fences(text, _trim_prose)


def _trim_prose(prose: str) -> str:
    return "\n".join(
        line if leave_prose_line(line) or "$" not in line else _trim_line(line)
        for line in prose.split("\n")
    )


def _trim_line(line: str) -> str:
    out: list[str] = []
    index = 0
    while index < len(line):
        code_end = read_inline_code_span(line, index) if line[index] == "`" else None
        end = code_end if code_end is not None else maths_span_end(line, index)
        if end is None:
            out.append(line[index])
            index += 1
            continue
        span = line[index:end]
        out.append(span if code_end is not None else f"${span[1:-1].strip()}$")
        index = end
    trimmed = "".join(out)
    # Trimming only takes the padding out of the formulas the phone reads: a line it would
    # pair differently ("so$x = 20$" glued a dollar to the next formula's) is kept as written.
    return trimmed if _pairs(trimmed) == [body.strip() for body in _pairs(line)] else line


def _pairs(line: str) -> list[str]:
    """The body of each ``$…$`` pair the phone reads in ``line``, in order."""
    return [line[start + 1 : end - 1] for start, end in maths_pairs(line)]
