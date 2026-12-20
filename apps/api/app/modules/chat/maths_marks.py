r"""Marks a reply writes that the phone draws wrong: a percent in maths, two word groups, a
fence closed at the end of its last line.

From the maths and chemistry rounds (2026-12-02), each a way TeX or Markdown reads a mark,
never a reading of the question:

- ``$r = 6% per year$``: in TeX a ``%`` starts a comment, so the line drew "r = 6" and
  dropped the rest. Inside inline maths an unescaped ``%`` is ``\%``, and the words after
  it to the maths' end are set upright as text: ``$r = 6\%\ \text{per year}$``.
- ``$Mass of N = 28.02\,\mathrm{g}$``: maths drops the spaces between letters, and the
  student read "MassofN". A name before the ``=`` made of words with spaces between them
  (a word of three letters or more among them) is text: ``\text{Mass of N} = …``.
- ``\text{requires} \text{showing}``: maths drops the space between two word groups, and
  the student read "requiresshowing". Two word groups with only spaces between are one,
  with the space inside it: ``\text{requires showing}``.
- ``{"label": …}```: a fence's closer written at the end of its last line is no closer to
  Markdown, so the fence ran on to the next ``` and the reply ended on a stray one. Inside
  an open fence, a line that ends on the opener's own run, with something before it, is
  that line and then the closer on its own, and a bare ``` left opening nothing at the
  reply's end goes.
- a ``math`` fence closed by ``$$``: a display equation opened as a fence and closed with
  the dollars a ``$$`` block closes with (a lesson, 2026-12-05). The fence ran on to the next
  ```, which was a practice card's opener, and the card showed as raw JSON. In a maths
  fence with no closer of its own before the next labelled fence, a line that is only
  ``$$`` or ``\]`` closing no display block of its own is the fence's closer.

Code and the inside of every fence are left alone for the first two.
"""

from __future__ import annotations

import re

from app.modules.chat.markdown_regions import leave_prose_line, rewrite_fenced
from app.services.text.inline_code import read_inline_code_span
from app.services.text.inline_maths import maths_span_end
from app.services.text.md_fence_scan import FenceMarker, fence_lang, read_fence_marker

_PERCENT = re.compile(r"(?<!\\)%")
# The words after a percent, to the maths' end: "per year", "p.a.".
_WORDS_AFTER = re.compile(r"(?<!\\)%[ \t]?([A-Za-z][A-Za-z. ]{0,40})$")
# A name in words before the "=": "Mass of N", "mass of H₂SO₄ per L".
_WORD_NAME = re.compile(r"^(\s*)([A-Za-z][\w₀-₉]*(?:[ \t]+[A-Za-z][\w₀-₉]*)+)(\s*=)")
_WORD = re.compile(r"[A-Za-z]{3,}")
# A function or a Greek letter spelled out is maths, never a name in words ("sin x").
_MATHS_WORDS = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "log",
        "ln",
        "exp",
        "lim",
        "max",
        "min",
        "theta",
        "alpha",
        "beta",
        "gamma",
        "delta",
        "omega",
        "lambda",
        "sigma",
        "mu",
        "pi",
        "phi",
    }
)
_TWO_GROUPS = re.compile(r"(?<![_^])\\text\{([^{}]*)\}\s+\\text\{([^{}]*)\}")


def _percent_maths(maths: str) -> str:
    words = _WORDS_AFTER.search(maths)
    if words is not None:
        maths = f"{maths[: words.start()]}%\\ \\text{{{words.group(1).strip()}}}"
    return _PERCENT.sub(r"\\%", maths)


def _word_name(maths: str) -> str:
    name = _WORD_NAME.match(maths)
    words = name.group(2) if name is not None else ""
    if name is None or "_" in words or not any(_WORD.fullmatch(w) for w in words.split()):
        return maths
    if any(w.lower() in _MATHS_WORDS for w in words.split()):
        return maths
    return f"{name.group(1)}\\text{{{name.group(2)}}}{name.group(3)}{maths[name.end() :]}"


def _joined_groups(maths: str) -> str:
    while (joined := _TWO_GROUPS.sub(r"\\text{\1 \2}", maths)) != maths:
        maths = joined
    return maths


def tidied_maths_marks(text: str) -> str:
    """``text`` with its percents, word names and word groups in inline maths drawn as
    written. Maths is what the phone draws as maths (``maths_span_end``: a span it shows as prose is left): a price's dollars
    ("$400,000 at 6% over 30 years is about $2,398") are no pair; code and fences stay."""
    if "$" not in text:
        return text
    return rewrite_fenced(text, _prose, lambda _opener, _body, _closer: None)


def _prose(prose: str) -> str:
    return "\n".join(
        line if leave_prose_line(line) or "$" not in line else _line(line)
        for line in prose.split("\n")
    )


def _line(line: str) -> str:
    out: list[str] = []
    done = index = 0
    while index < len(line):
        code_end = read_inline_code_span(line, index) if line[index] == "`" else None
        if code_end is not None:
            index = code_end
            continue
        end = maths_span_end(line, index) if line[index] == "$" else None
        if end is None:
            index += 1
            continue
        maths = line[index + 1 : end - 1]
        out += [line[done : index + 1], _word_name(_joined_groups(_percent_maths(maths)))]
        done = index = end - 1
        index += 1
    return "".join([*out, line[done:]])


def unglued_fence_closers(text: str) -> str:
    """``text`` with a closer written at the end of a fence's last line on its own line; the
    bare ``` that then opens nothing at the reply's end (the closer the model meant for the
    fence) goes."""
    out: list[str] = []
    opener = None
    opened_at = 0
    split = False
    pending = ""
    for line in text.split("\n"):
        marker = read_fence_marker(line)
        if pending and marker is not None and not marker.info and line.strip() == pending:
            # The model's own closer on the next line, after the glued one: no new fence.
            pending = ""
            continue
        if line.strip():
            pending = ""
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
        glued = body.endswith(run) and before.strip() and not before.endswith(opener.char)
        if glued and run not in before:
            out += [before.rstrip(), f"{opener.prefix}{run}"]
            opener, split, pending = None, True, run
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


_MATHS_FENCES = frozenset({"math", "latex", "tex", "equation"})
_DISPLAY_MARKS = frozenset({"$$", "\\[", "\\]"})
_DISPLAY_OPENERS = frozenset({"\\["})


def _own_closer_follows(lines: list[str], opener: FenceMarker) -> bool:
    """Whether the fence's own closer comes before the next labelled fence opens (or the
    reply ends): bare runs there pair among themselves, so an odd count leaves one that
    closes this fence, and an even count is a code block of its own after it."""
    bare = 0
    for line in lines:
        marker = read_fence_marker(line)
        if marker is None or marker.char != opener.char or marker.length < opener.length:
            continue
        if marker.info:
            break
        bare += 1
    return bare % 2 == 1


def _pairs_ahead(lines: list[str]) -> bool:
    """Whether another lone ``$$`` comes before the next fence marker: this one opens a block."""
    for line in lines:
        if read_fence_marker(line) is not None:
            return False
        if line.strip() == "$$":
            return True
    return False


def dollar_closed_maths_fences(text: str) -> str:
    """``text`` with a maths fence closed by ``$$`` or ``\\]`` closed by its own run instead.

    Only a fence with no closer of its own before the next fence opens: there the line is
    the closer of the display block the model began in its mind, and left alone the fence
    runs on into the next fence. A ``$$`` or ``\\[`` that opens a display block inside the
    fence pairs with the next one, which then closes it, not the fence.
    """
    lines = text.split("\n")
    out: list[str] = []
    opener: FenceMarker | None = None
    display = body = False
    for at, line in enumerate(lines):
        marker = read_fence_marker(line)
        if opener is None:
            if marker is not None and fence_lang(marker.info) in _MATHS_FENCES:
                opener, display, body = marker, False, False
            out.append(line)
            continue
        mark = line.strip()
        closer = f"{opener.prefix}{opener.char * opener.length}"
        opens = mark == "$$" and not display and _pairs_ahead(lines[at + 1 :])
        if mark in _DISPLAY_MARKS and mark not in _DISPLAY_OPENERS and body and not opens:
            if not _own_closer_follows(lines[at + 1 :], opener):
                # A display block opened inside keeps its closing line; a lone one is the
                # fence's closer itself.
                out += [line, closer] if display else [closer]
                opener = None
                continue
        if mark in _DISPLAY_MARKS:
            # "$$" toggles; "\\[" opens and "\\]" closes.
            display = (not display) if mark == "$$" else mark in _DISPLAY_OPENERS
        body = body or bool(mark)
        closes = marker is not None and marker.char == opener.char and not marker.info
        if closes and marker is not None and marker.length >= opener.length:
            opener = None
        out.append(line)
    return "\n".join(out)
