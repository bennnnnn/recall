"""The opening of a reply in plain words, for a line that shows it: the push that says an
answer is ready shows its first sentence, as live talk would say it (no markdown, no code
or table, LaTeX without its commands), never the marks that draw it.

The reply is cut as live talk cuts it (``sentences.SentenceSplitter``) and each piece made
plain (``spoken_reply.spoken``, with no language, so maths keeps its signs: "x^2 + 1"),
heading lines left out. Only the reply's start is read, ``_CHUNK`` characters at a time,
until the opening is long enough: a long reply costs no more than a short one.
"""

from __future__ import annotations

import re

from app.services.spoken.sentences import SentenceSplitter
from app.services.spoken.spoken_reply import spoken
from app.services.text.attachment_refs import without_attachment_refs

_CHUNK = 400
# Past this much of a reply without a sentence worth showing (a long code block first),
# there is no opening.
_READ_AT_MOST = 4_000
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
    head = _HEADING_LINE.sub("", without_attachment_refs(text[:_READ_AT_MOST]))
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
