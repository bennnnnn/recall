r"""Marks a reply writes that the phone draws wrong: a percent in maths, two word groups, a
fence closed at the end of its last line.

Three from one maths round (2026-12-02), each a way TeX or Markdown reads a mark, never a
reading of the question:

- ``$r = 6% per year$``: in TeX a ``%`` starts a comment, so the line drew "r = 6" and
  dropped the rest. Inside inline maths an unescaped ``%`` is ``\%``, and the words after
  it to the maths' end are set upright as text: ``$r = 6\%\ \text{per year}$``.
- ``\text{requires} \text{showing}``: maths drops the space between two word groups, and
  the student read "requiresshowing". Two word groups with only spaces between are one,
  with the space inside it: ``\text{requires showing}``.
- ``{"label": …}```: a fence's closer written at the end of its last line is no closer to
  Markdown, so the fence ran on to the next ``` and the reply ended on a stray one. Inside
  an open fence, a line that ends on the opener's own run, with something before it, is
  that line and then the closer on its own, and a bare ``` left opening nothing at the
  reply's end goes.

Code and the inside of every fence are left alone for the first two.
"""

from __future__ import annotations

import re

from app.modules.chat.tex_arithmetic import INLINE_MATH, masked
from app.services.md_fence_scan import read_fence_marker

_PERCENT = re.compile(r"(?<!\\)%")
# The words after a percent, to the maths' end: "per year", "p.a.".
_WORDS_AFTER = re.compile(r"(?<!\\)%(\s*)([A-Za-z][A-Za-z.\s]*?)\s*$")
_TWO_GROUPS = re.compile(r"\\text\{([^{}]*)\}\s+\\text\{([^{}]*)\}")


def _percent_maths(maths: str) -> str:
    words = _WORDS_AFTER.search(maths)
    if words is not None:
        maths = f"{maths[: words.start()]}%\\ \\text{{{words.group(2).strip()}}}"
    return _PERCENT.sub(r"\\%", maths)


def _joined_groups(maths: str) -> str:
    while (joined := _TWO_GROUPS.sub(r"\\text{\1 \2}", maths)) != maths:
        maths = joined
    return maths


def tidied_maths_marks(text: str) -> str:
    """``text`` with its percents and word groups in inline maths drawn as written."""
    shown = masked(text)
    edits: list[tuple[int, int, str]] = []
    for match in INLINE_MATH.finditer(shown):
        maths = text[match.start(1) : match.end(1)]
        tidy = _joined_groups(_percent_maths(maths)) if "%" in maths or "\\text" in maths else maths
        if tidy != maths:
            edits.append((match.start(1), match.end(1), tidy))
    for start, end, tidy in reversed(edits):
        text = text[:start] + tidy + text[end:]
    return text


def unglued_fence_closers(text: str) -> str:
    """``text`` with a closer written at the end of a fence's last line on its own line; the
    bare ``` that then opens nothing at the reply's end (the closer the model meant for the
    fence) goes."""
    out: list[str] = []
    opener = None
    opened_at = 0
    split = False
    for line in text.split("\n"):
        marker = read_fence_marker(line)
        if opener is None:
            opener, opened_at = marker, len(out)
            out.append(line)
            continue
        closes = marker is not None and marker.char == opener.char and not marker.info
        if closes and marker is not None and marker.length >= opener.length:
            opener = None
            out.append(line)
            continue
        run = opener.char * opener.length
        body = line.rstrip()
        before = body[: -len(run)]
        if body.endswith(run) and before.strip() and not before.endswith(opener.char):
            out += [before.rstrip(), run]
            opener, split = None, True
            continue
        out.append(line)
    if (
        split
        and opener is not None
        and not opener.info
        and not "".join(out[opened_at + 1 :]).strip()
    ):
        out = out[:opened_at]
    return "\n".join(out).rstrip() + "\n" if split else "\n".join(out)
