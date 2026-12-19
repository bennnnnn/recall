"""The opening of a reply in plain words, for a line that shows it: the push that says an
answer is ready shows its first sentence, as live talk would say it (no markdown, no code
or table, LaTeX as a student types it), never the marks that draw it.

The reply is cut as live talk cuts it (``sentences.SentenceSplitter``) and each piece made
plain (``spoken_reply.spoken``, with no language, so maths keeps its signs: "x^2 + 1"),
heading and rule lines left out. LaTeX is first written as a student types it
(``latex_markup.without_markup``: a Greek letter's command is its letter, "^\\circ" a degree
sign), and a lone letter or number in dollars ("Let $x$ be…") loses them. Only the reply's
start is read, ``_CHUNK`` characters at a time, until the opening is long enough: a long
reply costs no more than a short one.
"""

from __future__ import annotations

import re

from app.services.spoken.sentences import SentenceSplitter
from app.services.spoken.spoken_reply import spoken
from app.services.stem.latex_markup import without_markup
from app.services.text.attachment_refs import without_attachment_refs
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
# Maths in dollars, unwrapped before its LaTeX is written plainly: a span holding a LaTeX
# mark ("$\\frac{1}{2}$", "$30^\\circ$"), as ``spoken`` reads one, or a lone letter, word or
# number ("Let $x$ be…"). "$5 and $10" holds no mark and a space, so it stays money.
_DOLLAR_MATHS = re.compile(
    r"\$\$(.+?)\$\$"
    r"|(?<![\w$])\$([^$\n]*[\\^_{}=][^$\n]*|[A-Za-z]\w*|\d+(?:\.\d+)?)\$(?![\w$])"
)
# A list bullet or a quote mark that opens a piece: joined after the piece before it, it
# no longer starts a line, where ``spoken`` finds such marks ("- **Pack light**: …").
_LINE_MARK = re.compile(r"^\s*(?:[-*+•]\s+|>\s?)")
# An emphasis mark whose pair falls past the opening's end: "**Yes, you can," cut before
# "**". Only one opening a word: "2**3" and "my__notes" are code and names.
_LEFT_EMPHASIS = re.compile(r"(?<![\w*_])(?:\*\*|__)(?=\S)")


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


def _unwrapped(match: re.Match[str]) -> str:
    return match.group(1) if match.group(1) is not None else match.group(2)


def reply_opening(text: str, *, min_chars: int) -> str:
    """The reply's first sentences in plain words, at least ``min_chars`` long when the
    reply has that much (the caller cuts it to fit); "" when it has none."""
    # A picture's marker line (``[Image: /attachments/…/file]``) is no words.
    head = _without_titles(without_attachment_refs(text[:_READ_AT_MOST]))
    head = without_markup(_DOLLAR_MATHS.sub(_unwrapped, head))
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
            raw = f"{raw} {_LINE_MARK.sub('', piece.strip())}".strip()
            opening = _LEFT_EMPHASIS.sub("", spoken(raw, None)).strip()
            if len(opening) >= min_chars:
                return opening
    return opening
