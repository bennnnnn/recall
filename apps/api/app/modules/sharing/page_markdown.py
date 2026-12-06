"""A shared message's markdown as safe HTML: the blocks a chat uses and its cards.

Headings, paragraphs, lists (nested by indent), tables, quotes, rules, display maths and
code blocks; each line through ``page_inline``. Fences are read with the one grammar
(``services/text/md_fence_scan``). A card the page can draw is drawn: maths, the answer card,
and prose cards (a drafted email, a callout, a quote). One it cannot (a chart, a graph,
a simulation, a molecule, a calculator, a quiz) is a small "Open in Raylem to see this"
box. Any other fence is code, escaped.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from app.modules.sharing.page_copy import CopyKey
from app.modules.sharing.page_inline import inline_html, math_html
from app.modules.sharing.snapshot import FILE_LINE, HIDDEN_FENCE_LANGS, PHOTO_LINE
from app.services.text.md_fence_scan import iter_fences

_MATH_LANGS = frozenset({"math", "latex", "tex"})
_ANSWER_LANGS = frozenset({"answer", "result", "final"})
# Cards whose body is text the reader reads as it is (``body: "prose"`` in the phone's
# fence registry, ``apps/mobile/lib/fence/registry.ts``).
_PROSE_LANGS = frozenset(
    {
        "email",
        "quote",
        "blockquote",
        "tip",
        "note",
        "warning",
        "info",
        "important",
        "callout",
        "copy",
        "sms",
        "message",
        "reply",
        "twitter",
        "tweet",
        "x",
        "linkedin",
        "facebook",
        "fb",
        "instagram",
        "insta",
        "ig",
        "tiktok",
        "threads",
        "caption",
        "social",
    }
)
# Cards drawn from data only the app draws (the registry's ``body: "data"`` fences).
_APP_ONLY_LANGS = frozenset(
    {
        "compare",
        "comparison",
        "pros",
        "kv",
        "keyvalue",
        "fields",
        "steps",
        "step",
        "quiz",
        "clarify",
        "array",
        "arithmetic",
        "clock",
        "time",
        "mermaid",
        "chart",
        "vega",
        "vega-lite",
        "plot",
        "geometry",
        "graph",
        "simulation",
        "calculator",
        "chem_scene",
        "smiles",
        "chemistry",
        "molecule",
        "molecule3d",
        "mol3d",
        "3dmol",
    }
)
# The answer card's header lines (``apps/mobile/lib/answerNotation.ts``), never its value.
_ANSWER_HEADERS = frozenset({"verified: true", "verified: false", "label: answer"})
_CHEMISTRY_NOTATION = "notation: chemistry"
_ANSWER_PART = re.compile(r"part: [a-h]")

_HEADING = re.compile(r"(#{1,6})[ \t]+(.+)")
_LIST_ITEM = re.compile(r"([ \t]*)([-*+]|\d{1,9}[.)])[ \t]+(.*)")
_TABLE_DIVIDER_CELL = re.compile(r":?-{1,200}:?")
_RULE_CHARS = frozenset("-*_")
_MAX_QUOTE_DEPTH = 3
_TAB_WIDTH = 4


@dataclass(frozen=True)
class PageWords:
    """What the page writes around a message's own text, in the sharer's language."""

    open_in_app: str
    answer: str
    photo: str
    file: str

    @classmethod
    def of(cls, copy: dict[CopyKey, str]) -> PageWords:
        return cls(copy["open_in_app"], copy["answer"], copy["photo"], copy["file"])


def _indent_of(spaces: str) -> int:
    return len(spaces.replace("\t", " " * _TAB_WIDTH))


def _is_rule(line: str) -> bool:
    marks = line.replace(" ", "")
    return len(marks) >= 3 and len(set(marks)) == 1 and marks[0] in _RULE_CHARS


def _table_cells(line: str) -> list[str]:
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    cells: list[str] = []
    current: list[str] = []
    index = 0
    while index < len(row):
        if row.startswith("\\|", index):
            current.append("|")
            index += 2
            continue
        if row[index] == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(row[index])
        index += 1
    cells.append("".join(current).strip())
    return cells


def _is_table_divider(line: str) -> bool:
    if "-" not in line or "|" not in line:
        return False
    return all(_TABLE_DIVIDER_CELL.fullmatch(cell) for cell in _table_cells(line))


class _Blocks:
    """Reads prose line by line into HTML blocks."""

    def __init__(self, words: PageWords, depth: int) -> None:
        self.words = words
        self.depth = depth
        self.out: list[str] = []
        self.paragraph: list[str] = []
        self.items: list[tuple[int, bool, str]] = []

    def flush(self) -> None:
        if self.paragraph:
            self.out.append("<p>" + "<br>\n".join(self.paragraph) + "</p>")
            self.paragraph = []
        if self.items:
            self.out.append(_list_html(self.items))
            self.items = []

    def line_html(self, line: str) -> str:
        stripped = line.strip()
        if stripped == PHOTO_LINE:
            return f'<span class="attachment">{html.escape(self.words.photo)}</span>'
        if stripped == FILE_LINE:
            return f'<span class="attachment">{html.escape(self.words.file)}</span>'
        return inline_html(stripped)

    def read(self, text: str) -> str:
        lines = text.split("\n")
        index = 0
        while index < len(lines):
            index = self.read_line(lines, index)
        self.flush()
        return "\n".join(self.out)

    def read_line(self, lines: list[str], index: int) -> int:
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            self.flush()
            return index + 1
        display = _display_math(lines, index)
        if display is not None:
            self.flush()
            self.out.append(math_html(display[0], display=True))
            return display[1]
        if stripped.startswith(">") and self.depth < _MAX_QUOTE_DEPTH:
            return self.read_quote(lines, index)
        if index + 1 < len(lines) and "|" in stripped and _is_table_divider(lines[index + 1]):
            return self.read_table(lines, index)
        heading = _HEADING.fullmatch(stripped)
        if heading:
            self.flush()
            level = min(len(heading.group(1)) + 1, 6)
            self.out.append(f"<h{level}>{inline_html(heading.group(2).rstrip('# '))}</h{level}>")
            return index + 1
        if _is_rule(stripped):
            self.flush()
            self.out.append("<hr>")
            return index + 1
        item = _LIST_ITEM.fullmatch(line)
        if item:
            if self.paragraph:
                self.flush()
            ordered = item.group(2)[0].isdigit()
            self.items.append((_indent_of(item.group(1)), ordered, item.group(3)))
            return index + 1
        if self.items and line[:1] in " \t":
            # A line under a list item, indented: the item goes on.
            indent, ordered, text = self.items[-1]
            self.items[-1] = (indent, ordered, f"{text}\n{stripped}")
            return index + 1
        if self.items:
            self.flush()
        self.paragraph.append(self.line_html(line))
        return index + 1

    def read_quote(self, lines: list[str], index: int) -> int:
        self.flush()
        quoted: list[str] = []
        while index < len(lines) and lines[index].strip().startswith(">"):
            body = lines[index].strip()[1:]
            quoted.append(body[1:] if body.startswith(" ") else body)
            index += 1
        inner = _Blocks(self.words, self.depth + 1).read("\n".join(quoted))
        self.out.append(f"<blockquote>{inner}</blockquote>")
        return index

    def read_table(self, lines: list[str], index: int) -> int:
        self.flush()
        header = _table_cells(lines[index])
        rows: list[list[str]] = []
        index += 2
        while index < len(lines) and "|" in lines[index] and lines[index].strip():
            rows.append(_table_cells(lines[index]))
            index += 1
        head = "".join(f"<th>{inline_html(cell)}</th>" for cell in header)
        body = "".join(
            "<tr>" + "".join(f"<td>{inline_html(cell)}</td>" for cell in row) + "</tr>"
            for row in rows
        )
        self.out.append(
            f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>"
        )
        return index


# How far a display block's opener looks for its closer. Unbounded, every unclosed "$$" line
# scanned the rest of the message: a message of them cost O(lines²) on each page view.
_DISPLAY_MAX_LINES = 60


def _display_math(lines: list[str], index: int) -> tuple[str, int] | None:
    """Display maths starting at ``lines[index]`` (``$$`` or ``\\[``): its TeX and the next line."""
    stripped = lines[index].strip()
    for opener, closer in (("$$", "$$"), ("\\[", "\\]")):
        if not stripped.startswith(opener):
            continue
        rest = stripped[len(opener) :]
        if rest.endswith(closer) and len(rest) > len(closer):
            return rest[: -len(closer)], index + 1
        if rest.endswith(closer) or closer in rest:
            # "$$x$$ and more" is inline maths inside a paragraph.
            return None
        body = [rest]
        for end in range(index + 1, min(len(lines), index + 1 + _DISPLAY_MAX_LINES)):
            line = lines[end].strip()
            if line.endswith(closer):
                body.append(line[: -len(closer)])
                return "\n".join(body), end + 1
            body.append(line)
        return None
    return None


def _list_html(items: list[tuple[int, bool, str]]) -> str:
    out: list[str] = []
    stack: list[tuple[int, bool]] = []

    def close() -> None:
        _indent, ordered = stack.pop()
        out.append("</li></ol>" if ordered else "</li></ul>")

    for indent, ordered, text in items:
        while stack and indent < stack[-1][0]:
            close()
        if stack and indent == stack[-1][0] and ordered != stack[-1][1]:
            close()
        if not stack or indent > stack[-1][0]:
            out.append("<ol>" if ordered else "<ul>")
            stack.append((indent, ordered))
        else:
            out.append("</li>")
        out.append("<li>" + "<br>\n".join(inline_html(part) for part in text.split("\n")))
    while stack:
        close()
    return "".join(out)


def _answer_html(body: str, words: PageWords) -> str:
    lines = [line.strip() for line in body.strip().split("\n")]
    chemistry = False
    while len(lines) > 1 and (
        lines[0] in _ANSWER_HEADERS
        or lines[0] == _CHEMISTRY_NOTATION
        or _ANSWER_PART.fullmatch(lines[0])
    ):
        chemistry = chemistry or lines[0] == _CHEMISTRY_NOTATION
        lines.pop(0)
    value = "\n".join(lines).strip()
    if chemistry or "$" in value:
        shown = "<br>\n".join(inline_html(line) for line in value.split("\n"))
    else:
        shown = math_html(value, display=True)
    label = html.escape(words.answer)
    return f'<div class="answer"><div class="answer-label">{label}</div>{shown}</div>'


def _fence_html(lang: str, body: str, words: PageWords, depth: int) -> str:
    if lang in HIDDEN_FENCE_LANGS:
        return ""
    if lang in _MATH_LANGS:
        return math_html(body, display=True)
    if lang in _ANSWER_LANGS:
        return _answer_html(body, words)
    if lang in _PROSE_LANGS or lang.startswith("callout-"):
        return f'<div class="card">{markdown_html(body, words, depth=depth + 1)}</div>'
    if lang in _APP_ONLY_LANGS:
        return f'<div class="in-app">{html.escape(words.open_in_app)}</div>'
    label = f'<div class="code-lang">{html.escape(lang)}</div>' if lang else ""
    code = html.escape(body.rstrip("\n"))
    return f'<div class="code">{label}<pre><code>{code}</code></pre></div>'


def markdown_html(text: str, words: PageWords, *, depth: int = 0) -> str:
    """A message's markdown as HTML: prose blocks between its fences."""
    parts: list[str] = []
    cursor = 0
    for fence in iter_fences(text):
        parts.append(_Blocks(words, depth).read(text[cursor : fence.start]))
        if depth < _MAX_QUOTE_DEPTH:
            parts.append(
                _fence_html(fence.lang, text[fence.body_start : fence.body_end], words, depth)
            )
        cursor = fence.end
    parts.append(_Blocks(words, depth).read(text[cursor:]))
    return "\n".join(part for part in parts if part)
