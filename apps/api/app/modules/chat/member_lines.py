"""A list item's members, written without their marks or at the margin, nested under it.

The scan layout nests each item's members four spaces in, as a list (``SCAN_LAYOUT``). From
the 590-turn live test (2026-12-03), three ways a model missed it, each drawn wrong:

- members at the margin: "1. **Strong grades** — …" then "- Chemistry matters a lot…" read
  as a second list that broke the numbering (maya#36);
- members indented with no mark: "1. **Scalar vs vector** — …" then "    distance, speed,
  mass → scalars" joined the item's own line (leo#38);
- formulas indented four spaces under a paragraph: "    along the slope: $mg\\sin\\theta$"
  became a code block that showed the LaTeX source (leo#36).

The first two become nested members ("    - …") of the item just above them, with no blank
line between (a line kept apart by its own hard break, as calculation rows are, stays); the third becomes a list, one line per formula, when every line of the block
holds typeset maths (a block of real code has none). Fences and display formulas stay as
written. The phone's twin is apps/mobile/lib/markdown/memberLines.ts; both are held to
docs/fixtures/presentation_cases.json.
"""

from __future__ import annotations

import re

from app.modules.chat.markdown_regions import display_math_lines, map_prose_outside_fences
from app.services.text.md_fence_scan import FenceMarker, read_fence_marker

# A list item: its indent, its mark ("1." or "-"), then words.
_ITEM = re.compile(r"^(?P<indent>[ \t]*)(?P<mark>[0-9]{1,3}[.)]|[-*+])[ \t]+\S")
_MARGIN_BULLET = re.compile(r"^[-*+][ \t]+\S")
_INDENTED = re.compile(r"^(?P<indent> {2,}|\t+)(?P<body>\S.*)$")
# What an indented line may hold that is no member: a list item, a table row, a quote, a
# display formula (a fence is read as one, ``_nest``).
_NOT_A_MEMBER = re.compile(r"^(?:[0-9]{1,3}[.)][ \t]|[-*+][ \t]|\||>|\$\$|\\\[)")
# Inline maths with a TeX command inside dollars ("$mg\\sin\\theta$"): PHP's "$user_id" or a
# shell's "$HOME" has none.
_MATH_SPAN = re.compile(r"\$([^$\n]*)\$")
_TEX_COMMAND = re.compile(r"\\[A-Za-z]")
_CODE_INDENT = re.compile(r"^(?: {4,}|\t)")
# An item whose own line stops mid-sentence, on a word or a comma: the indented lines under
# it go on with the sentence ("1. It's a" then "   **linear equation**"), so only a formula
# among them is a member.
_MID_SENTENCE = re.compile(r"(?:[^\W_]|,)$")
# An item whose line is a bold title alone ("1. 🧠 **Do a focused review**"): the unmarked line
# just under it says what the title means, so it stays a line of text under the title (a hard
# break ends the title, as a dashed label's is drawn, the owner's layout of 2026-12-12), never
# a member: "Pick only the highest-value topics. For each one, write:" was made a bullet beside
# the very members it introduced (QA chat, 2026-12-12).
_SENTENCE_END = re.compile(r"[.!?:]\s*$")
_TITLE_ONLY = re.compile(
    r"^[ \t]*(?:[0-9]{1,3}[.)]|[-*+])[ \t]+(?:[^\w\s*]{1,8}[ \t]+)?\*\*[^*\n]+\*\*:?[ \t]*\\?$"
)


def _width(indent: str) -> int:
    return len(indent.replace("\t", "    "))


def _member_indent(item: re.Match[str]) -> str:
    """Where a member of ``item`` starts: four spaces past a numbered item, two past a bullet."""
    return " " * (_width(item.group("indent")) + (4 if item.group("mark")[0].isdigit() else 2))


def _hard_break(line: str) -> bool:
    return line.endswith(("  ", "\\"))


def _content_column(item: re.Match[str]) -> int:
    """Where the item's own text starts ("1. " puts it at 3)."""
    return _width(item.string[: item.end() - 1])


def _plain_line(line: str, owner: re.Match[str]) -> str | None:
    """``line``'s text when it is unmarked and indented within ``owner``'s item."""
    indented = _INDENTED.match(line)
    # A formula under the title is a member, as before ("**Series**:" over "$\\sum …$").
    if indented is None or _NOT_A_MEMBER.match(indented.group("body")):
        return None
    if indented.group("body").startswith(("$", "```", "~~~")):
        # A formula is a member, and a fence ends the description: its lines are its own.
        return None
    width = _width(indented.group("indent"))
    inside = _width(owner.group("indent")) < width < _content_column(owner) + 4
    return indented.group("body") if inside else None


def _description(lines: list[str], index: int, owner: re.Match[str] | None) -> int:
    """How many lines from ``index``, just under ``owner``'s bold title alone, are the title's
    description: unmarked, up to the first that ends a sentence. One line is a description
    when it is a sentence (four words or a closing mark); several, when they end one, so a
    list with no marks ("displacement", "velocity", "force") stays members (review of #3038).
    0 when they are none."""
    above = lines[index - 1] if index else ""
    if owner is None or above != owner.string or not _TITLE_ONLY.match(above):
        return 0
    texts: list[str] = []
    for line in lines[index:]:
        text = _plain_line(line, owner)
        # A line goes on with the description only when it continues its sentence (lower
        # case): "Skip the all-nighter." after "Aim for eight hours tonight" is a point of its
        # own (review of #3038).
        if text is None or (texts and not text[:1].islower()):
            break
        texts.append(text)
        if _SENTENCE_END.search(text):
            break
    if not texts:
        return 0
    # Another unmarked point right after it: the lines are a list with no marks, members all.
    after = index + len(texts)
    if after < len(lines) and _plain_line(lines[after], owner) is not None:
        return 0
    ended = _SENTENCE_END.search(texts[-1]) is not None
    if len(texts) == 1:
        return 1 if ended or len(texts[0].split()) >= 4 else 0
    return len(texts) if ended else 0


def _member(line: str, above: str, owner: re.Match[str] | None) -> str | None:
    """``line`` as a nested member of ``owner``, or None when it is no member of it."""
    if owner is None:
        return None
    if _MARGIN_BULLET.match(line):
        numbered_at_margin = owner.group("mark")[0].isdigit() and not owner.group("indent")
        return _member_indent(owner) + line if numbered_at_margin else None
    indented = _INDENTED.match(line)
    if indented is None or _NOT_A_MEMBER.match(indented.group("body")):
        return None
    # A run of lines kept apart by hard breaks is the item's on purpose: a calculation's rows
    # under their item (``layout_calculations``).
    if _hard_break(line) or _hard_break(above):
        return None
    # The item's line stops mid-sentence, or the line just above ends on a comma: this line goes
    # on with it ("   $\\sum \\frac{1}{n^2} = \\frac{\\pi^2}{6}$," then "   known as the Basel
    # problem").
    stops_mid = _MID_SENTENCE.search(owner.string.rstrip()) or above.rstrip().endswith(",")
    if stops_mid and not indented.group("body").startswith("$"):
        return None
    width = _width(indented.group("indent"))
    # Four or more past the item's content column is code, as CommonMark reads it ("1. Run
    # this:" then "       npm install": content at 3, code from 7).
    if width <= _width(owner.group("indent")) or width >= _content_column(owner) + 4:
        return None
    return f"{_member_indent(owner)}- {indented.group('body')}"


def _typeset(line: str) -> bool:
    """A maths span on ``line`` holds a TeX command (spans read once each: linear)."""
    return any(_TEX_COMMAND.search(span) for span in _MATH_SPAN.findall(line))


def _formula_block(lines: list[str], start: int, display: list[bool]) -> int:
    """The end of the indented block at ``start`` when every line holds typeset maths."""
    end = start
    while end < len(lines) and lines[end].strip() and _CODE_INDENT.match(lines[end]):
        if display[end] or not _typeset(lines[end]):
            return start
        end += 1
    return end


def _nest(prose: str) -> str:
    lines = prose.split("\n")
    display = display_math_lines(lines)
    out: list[str] = []
    # The item the lines just above belong to, while no blank line has come between.
    owner: re.Match[str] | None = None
    # The line above is blank, and the text before it a paragraph or a heading, not a list.
    under_paragraph = False
    # A fence indented under a list item ("    ```bash"): its lines are its own.
    inner: FenceMarker | None = None
    index = 0
    while index < len(lines):
        line = lines[index]
        marker = read_fence_marker(line.lstrip(" \t"))
        if inner is not None or (marker is not None and "|" not in marker.info):
            if inner is None:
                inner = marker
            elif marker is not None and marker.closes(inner):
                inner = None
            out.append(line)
            index += 1
            continue
        if not line.strip():
            under_paragraph = owner is None and bool(out) and bool(out[-1].strip())
            owner = None
            out.append(line)
            index += 1
            continue
        above = lines[index - 1] if index else ""
        described = 0 if display[index] else _description(lines, index, owner)
        if described:
            # Once: a presented reply's title already ends in its break.
            out[-1] = out[-1].rstrip().removesuffix("\\") + "\\"
            out.extend(lines[index : index + described])
            index += described
            continue
        member = None if display[index] else _member(line, above, owner)
        if member is not None:
            out.append(member)
            index += 1
            continue
        end = _formula_block(lines, index, display) if under_paragraph else index
        if end > index:
            out.extend(f"- {row.lstrip()}" for row in lines[index:end])
            index = end
            under_paragraph = False
            continue
        item = _ITEM.match(line)
        if item is not None:
            owner = item
        elif not line.startswith((" ", "\t")):
            owner = None
        under_paragraph = False
        out.append(line)
        index += 1
    return "\n".join(out)


def nest_member_lines(text: str) -> str:
    """``text`` with each list item's unmarked or margin members nested under it, and a block
    of indented formulas under a paragraph made a list (module docstring)."""
    if not text or "\n" not in text:
        return text
    return map_prose_outside_fences(text, _nest)
