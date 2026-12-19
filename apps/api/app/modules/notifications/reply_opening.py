"""The opening of a reply in plain words, for a line that shows it: the push that says an
answer is ready shows its first sentence, as live talk would say it (no markdown, no code
or table, LaTeX without its commands), never the marks that draw it.

The reply is cut as live talk cuts it (``sentences.SentenceSplitter``) and each piece made
plain (``spoken_reply.spoken``, with no language, so maths keeps its signs: "x^2 + 1"),
headings left out. Only the reply's start is read, ``_CHUNK`` characters at a time, until
the opening is long enough: a long reply costs no more than a short one.
"""

from __future__ import annotations

import re

from app.services.spoken.sentences import SentenceSplitter
from app.services.spoken.spoken_reply import spoken

_CHUNK = 400
# Past this much of a reply without a sentence worth showing (a long code block first),
# there is no opening.
_READ_AT_MOST = 4_000
# A heading is a title, not the answer: "## Lisbon" above "Yes, the night train runs daily."
_HEADING = re.compile(r"^\s*#{1,6}\s")


def reply_opening(text: str, *, min_chars: int) -> str:
    """The reply's first sentences in plain words, at least ``min_chars`` long when the
    reply has that much (the caller cuts it to fit); "" when it has none."""
    splitter = SentenceSplitter()
    opening = ""
    start = 0
    while len(opening) < min_chars and start < min(len(text), _READ_AT_MOST):
        chunk = text[start : start + _CHUNK]
        start += _CHUNK
        last = start >= len(text) or start >= _READ_AT_MOST
        pieces = splitter.feed(chunk) + (splitter.flush() if last else [])
        for piece in pieces:
            words = "" if _HEADING.match(piece) else spoken(piece, None)
            if words:
                opening = f"{opening} {words}".strip()
            if len(opening) >= min_chars:
                break
    return opening
