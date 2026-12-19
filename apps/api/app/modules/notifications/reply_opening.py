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

_CHUNK = 400
# Past this much of a reply without a sentence worth showing (a long code block first),
# there is no opening.
_READ_AT_MOST = 4_000
# A rule between sections (``finalize_parts`` puts "---" between a reply's parts), and a
# setext heading's title with its underline ("Overview\n========").
_SETEXT_HEADING = re.compile(r"^[ \t]*\S[^\n]*\n[ \t]*(?:=+|-{3,})[ \t]*$\n?", re.MULTILINE)
_RULE_LINE = re.compile(r"^[ \t]*(?:-{3,}|\*{3,}|_{3,}|={3,})[ \t]*$\n?", re.MULTILINE)
# A lone letter, word or number in dollars is maths with nothing to draw: "Let $x$ be…".
# "$5 and $10" has a space inside, so it stays money.
_LONE_MATHS = re.compile(r"(?<![$\w])\$([A-Za-z]\w*|\d+(?:\.\d+)?)\$(?![$\w])")
# A heading is a title, not the answer: "## Lisbon" above "Yes, the night train runs daily."
# The whole line goes before the reply is cut ("## 1. Overview" would be cut after "1.").
_HEADING_LINE = re.compile(r"^[ \t]*#{1,6}[ \t][^\n]*\n?", re.MULTILINE)
# A list bullet or a quote mark that opens a piece: joined after the piece before it, it
# no longer starts a line, where ``spoken`` finds such marks ("- **Pack light**: …").
_LINE_MARK = re.compile(r"^\s*(?:[-*+•]\s+|>\s?)")
# Emphasis marks whose pair falls past the opening's end: "**Yes, you can," cut before "**".
_LEFT_EMPHASIS = re.compile(r"\*\*|__")


def reply_opening(text: str, *, min_chars: int) -> str:
    """The reply's first sentences in plain words, at least ``min_chars`` long when the
    reply has that much (the caller cuts it to fit); "" when it has none."""
    # A picture's marker line (``[Image: /attachments/…/file]``) is no words.
    head = without_attachment_refs(text[:_READ_AT_MOST])
    for line in (_SETEXT_HEADING, _RULE_LINE, _HEADING_LINE):
        head = line.sub("", head)
    head = _LONE_MATHS.sub(r"\1", without_markup(head))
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
