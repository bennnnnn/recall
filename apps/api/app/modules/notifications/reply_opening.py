"""The opening of a reply in plain words, for a line that shows it: the push that says an
answer is ready shows its first sentence, as live talk would say it (no markdown, no code
or table, LaTeX as a student types it), never the marks that draw it.

The reply is cut as live talk cuts it (``sentences.SentenceSplitter``) and each piece made
plain (``spoken_reply.spoken``, with no language, so maths keeps its signs: "x^2 + 1"),
heading and rule lines left out; the opening ends before a sentence whose LaTeX no reader
writes as signs ("\\int", "\\vec"), never showing its source. LaTeX is first written as a
student types it (``latex_markup.without_markup``: a Greek letter's command is its letter,
"^\\circ" a degree sign), and a lone letter or number in dollars ("Let $x$ be…") loses
them. What is no maths is held as written, out of ``spoken``'s reach: a code span's words
without the backticks ("`__init__`" stays "__init__", never read as bold), and a dollar
sign, escaped ("\\$773") or not ("($$)" for a price range). A bare link, read on a screen,
keeps its site ("visit example.com for details"). Only the reply's start is read, ``_CHUNK``
characters at a time, until the opening is long enough: a long reply costs no more than a
short one.
"""

from __future__ import annotations

import re

from app.services.spoken.sentences import SentenceSplitter
from app.services.spoken.spoken_reply import spoken
from app.services.stem.latex_markup import without_markup
from app.services.text.attachment_refs import without_attachment_refs
from app.services.text.display_dollars import find_display_dollars
from app.services.text.inline_maths import maths_spans
from app.services.text.md_fence_scan import line_fences

_CHUNK = 400
# Past this much of a reply without a sentence worth showing (a long code block first),
# there is no opening.
_READ_AT_MOST = 4_000
# Lines that are no words, left out outside code fences only (a fence's "---" is YAML): a
# heading ("## Lisbon" above "Yes, the night train runs daily."; the whole line, or "## 1.
# Overview" would be cut after "1."), a rule (``finalize_parts`` puts "---" between a
# reply's parts), and a setext heading's title with its underline ("Overview\n========").
_HEADING = re.compile(r"^[ \t]*#{1,6}[ \t]")
_RULE = re.compile(r"^[ \t]*(?:-{3,}|\*{3,}|_{3,}|={3,})[ \t]*$")
_UNDERLINE = re.compile(r"^[ \t]*(?:=+|-{3,})[ \t]*$")
# Maths is unwrapped as the phone draws it, before its LaTeX is written plainly: each "$$"
# formula ``display_dollars`` finds ("($$)" and "$$$" are price tiers) and each inline span
# (``inline_maths.maths_spans``: "$5 and $10" and "$5 per kg$" stay as written).
# A markdown escape outside code: the phone draws "my\\_file" as "my_file".
_MARKDOWN_ESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])")
# A sub- or superscript in braces, written as typed: "x^{2}" is "x^2", "x_{n+1}" "x_(n+1)".
_BRACED_SCRIPT = re.compile(r"([\^_])\{([^{}]*)\}")
# Held out of ``spoken``'s reach in private-use characters, put back at the end: a dollar
# sign that is no maths, and each inline code span's words (``_CODE_BASE`` + its index).
_DOLLAR = "\ue000"
_CODE_BASE = 0xE100
_HELD = re.compile("[\ue000\ue100-\ue8ff]")
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
# An address may hold brackets in pairs (".../wiki/Mercury_(planet)").
_ADDRESS = r"(?:[^\s()]|\([^\s()]*\))*"
# A markdown link: its words. A bare link, in brackets or not: its site.
_MARKDOWN_LINK = re.compile(rf"!?\[([^\]]*)\]\({_ADDRESS}\)")
# An autolink: its address, read as a bare link ("<https://example.com>").
_AUTOLINK = re.compile(r"<(https?://[^\s<>]+)>")
_BARE_URL = re.compile(rf"https?://(?:www\.)?([^\s/?#()]+){_ADDRESS}?(?=[.,;:!?)]*(?:\s|$))")
# A list bullet or a quote mark that opens a piece: joined after the piece before it, it
# no longer starts a line, where ``spoken`` finds such marks ("- **Pack light**: …").
_LINE_MARK = re.compile(r"^\s*(?:[-*+•]\s+|>\s?)")
# An emphasis mark whose pair falls past the opening's end: "**Yes, you can," cut before
# "**". Only one opening a word: "2**3" and "my__notes" are code and names.
_LEFT_EMPHASIS = re.compile(r"(?<![\w*_])(?:\*\*|__)(?=\S)")
# LaTeX no reader writes as a sign: a command ("\\int", "\\sum", "\\vec"), a braced script
# left over or an escaped brace ("\\{1, 2\\}"), as ``latex_check`` counts LaTeX in prose. A
# sentence holding one would show its source, so the opening ends before it (code spans are
# held apart).
_LATEX_SOURCE = re.compile(r"\\[A-Za-z]+|[\^_]\{|\\[{}]")
# A piece the next follows on from with a space: it ends a sentence or a clause, or opens
# what follows ("Here's a plan:").
_JOINED_ON = re.compile("[.!?\u2026:;,][\"'\u201d\u2019)\\]*_]*$")
# A piece that ends a sentence: the opening never stops on half of one ("To find the area,").
_SENTENCE_END = re.compile("[.!?\u2026][\"'\u201d\u2019)\\]*]*$")


def _without_titles(text: str) -> str:
    """``text`` without its heading, rule and setext lines; a code fence's lines kept."""
    lines = text.split("\n")
    fences = line_fences(text)
    kept: list[str] = []
    underline = False
    for index, line in enumerate(lines):
        if underline:  # a setext title's underline, "=" alone included
            underline = False
            continue
        if fences[index] is not None:
            kept.append(line)
            continue
        following = lines[index + 1] if index + 1 < len(lines) else ""
        prose_next = index + 1 < len(lines) and fences[index + 1] is None
        titled = line.strip() and prose_next and _UNDERLINE.match(following)
        if titled:
            underline = True
            continue
        if _HEADING.match(line) or _RULE.match(line):
            continue
        kept.append(line)
    return "\n".join(kept)


def _maths_unwrapped(line: str) -> str:
    """``line`` with each inline maths span the phone draws in place of its dollars."""
    out: list[str] = []
    at = 0
    for start, end in maths_spans(line):
        out.append(line[at:start] + line[start + 1 : end - 1])
        at = end
    return "".join(out) + line[at:]


def _display_unwrapped(text: str) -> str:
    out: list[str] = []
    at = 0
    for start, end in find_display_dollars(text):
        out.append(text[at:start] + text[start + 2 : end - 2])
        at = end
    return "".join(out) + text[at:]


def _scripts_plain(maths: str) -> str:
    def plain(match: re.Match[str]) -> str:
        mark, body = match.groups()
        return f"{mark}{body}" if len(body) == 1 or body.isalnum() else f"{mark}({body})"

    return _BRACED_SCRIPT.sub(plain, maths)


def _held_code(text: str, held: list[str]) -> str:
    """``text`` with each inline code span outside a fence held in ``held``."""

    def hold(match: re.Match[str]) -> str:
        held.append(match.group(1))
        return chr(_CODE_BASE + len(held) - 1)

    fences = line_fences(text)
    lines = text.split("\n")
    return "\n".join(
        line if fences[index] is not None else _CODE_SPAN.sub(hold, line)
        for index, line in enumerate(lines)
    )


def _restored(text: str, held: list[str]) -> str:
    def back(match: re.Match[str]) -> str:
        char = match.group(0)
        return "$" if char == _DOLLAR else held[ord(char) - _CODE_BASE]

    return _HELD.sub(back, text)


def _plain_head(text: str, held: list[str]) -> str:
    """The reply's start with no picture markers, titles, LaTeX or bare links; its code
    spans and the dollars that are no maths held (``_restored`` puts them back)."""
    head = _HELD.sub("", text[:_READ_AT_MOST])
    # Code is held first: "`echo \\$HOME`" shows its escaped dollar as written.
    head = _held_code(without_attachment_refs(head), held).replace("\\$", _DOLLAR)
    head = _AUTOLINK.sub(r"\1", _MARKDOWN_LINK.sub(r"\1", _without_titles(head)))
    head = _BARE_URL.sub(r"\1", head)
    lines = _display_unwrapped(head).split("\n")
    head = "\n".join(_maths_unwrapped(line) for line in lines)
    return _scripts_plain(without_markup(head)).replace("$", _DOLLAR)


def reply_opening(text: str, *, min_chars: int) -> str:
    """The reply's first sentences in plain words, at least ``min_chars`` long when the
    reply has that much (the caller cuts it to fit); "" when it has none."""
    held: list[str] = []
    head = _plain_head(text, held)
    cut = len(text) > _READ_AT_MOST
    splitter = SentenceSplitter()
    raw = ""
    opening = ""
    for start in range(0, len(head), _CHUNK):
        last = start + _CHUNK >= len(head)
        pieces = splitter.feed(head[start : start + _CHUNK])
        # The piece left at the end of a reply cut short is half a sentence: not shown.
        if last and not cut:
            pieces += splitter.flush()
        for piece in pieces:
            # Made plain together, not piece by piece: a bold span the cut split in two is
            # still one pair ("**Yes, you can bring it, but in your carry-on.**").
            # A line that ends on no mark (a list item, "**Given:** m = 2 kg") is not run into
            # the next one: "Wake at 7 every day; Study maths for two hours".
            joint = " " if not raw or _JOINED_ON.search(raw) else "; "
            raw = f"{raw}{joint}{_LINE_MARK.sub('', piece.strip())}".strip()
            plain = _LEFT_EMPHASIS.sub("", spoken(raw, None))
            # Checked before ``spoken`` too: it drops the commands inside a card's "\(…\)".
            if _LATEX_SOURCE.search(raw) or _LATEX_SOURCE.search(plain):
                return opening if _SENTENCE_END.search(opening) else ""
            opening = _restored(_MARKDOWN_ESCAPE.sub(r"\1", plain), held).strip()
            if len(opening) >= min_chars:
                return opening
    return opening
