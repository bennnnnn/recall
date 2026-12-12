"""A written piece in its card, and no paragraph bold from end to end.

The layout bolds a key phrase (``SCAN_LAYOUT``), and a piece written for the user to use goes
whole in a card (``DRAFT_CARD_RULE``, the owner, 2026-11-09). An essay chat (QA, 2026-12-11)
got its sample introduction, its conclusion and "a counterargument paragraph for my side" each
as one paragraph in bold from the first word to the last, and "give me a body paragraph about
connection", read as the prose request it is, as a loose paragraph: the prose hint asks for the
card, and HY4 Flash left it out.

A paragraph of two sentences or more wholly in one bold span loses the bold, on any turn. On a
turn that asks for prose (``writing_request_kind``), a reply of plain paragraphs, with no card,
heading, list, quote or table, is the piece: it goes in a ```copy card, a short lead ending in
":" and a closing question left outside it. A reply whose piece's edges are not clear (a short
remark first or last), or that holds no piece (a question back, a refusal, a line or two), is
left as written (review of #3019).
"""

from __future__ import annotations

import re

from app.modules.chat.markdown_regions import map_prose_outside_fences
from app.modules.turn_reading.writing_kind import writing_request_kind

# One bold span holding the whole paragraph, with no bold inside it.
_WHOLE_BOLD = re.compile(r"\*\*(?P<body>[^*\n](?:[^*]|\*(?!\*))*?[^*\s])\*\*")
# A sentence's end: a stop, then a space or the end (a closing quote may stand between).
_SENTENCE_END = re.compile(r"[.!?][\"'\u201d\u2019)]?(?=\s|$)")
# A line that is a list item, a heading, a quote or a table row.
_STRUCTURED = re.compile(r"^\s*(?:[-*+•]\s|\d{1,3}[.)]\s|#|>|\|)", re.MULTILINE)
_PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n")
_MIN_SENTENCES = 2
# A lead ("Here's one for your side:") and a closing question are short.
_ASIDE_MAX_WORDS = 30
# A paragraph this short at either end of a piece of several is a remark, not the piece's.
_EDGE_MAX_WORDS = 15
# Shorter than this is no piece to copy: a question back, a refusal, a note (review of #3019).
_PIECE_MIN_WORDS = 40


def _sentences(text: str) -> int:
    return len(_SENTENCE_END.findall(text))


def _whole_bold_body(paragraph: str) -> str | None:
    """The text of ``paragraph`` when it is one bold span of two sentences or more."""
    stripped = paragraph.strip()
    if _STRUCTURED.match(stripped):
        return None
    match = _WHOLE_BOLD.fullmatch(stripped)
    if match is None or _sentences(match["body"]) < _MIN_SENTENCES:
        return None
    return match["body"]


def without_bold_paragraphs(text: str) -> str:
    """``text`` with each paragraph bold from end to end set plain."""
    if "**" not in text:
        return text

    def rewrite(prose: str) -> str:
        paragraphs = re.split(r"(\n[ \t]*\n)", prose)
        for index in range(0, len(paragraphs), 2):
            body = _whole_bold_body(paragraphs[index])
            if body is not None:
                paragraph = paragraphs[index]
                paragraphs[index] = paragraph[: len(paragraph) - len(paragraph.lstrip())] + body
        return "".join(paragraphs)

    return map_prose_outside_fences(text, rewrite)


def _aside(paragraph: str, *, ending: str) -> bool:
    """A short paragraph ending on ``ending``: a lead's ":" or a closing question's "?"."""
    return _words(paragraph) <= _ASIDE_MAX_WORDS and paragraph.rstrip().endswith(ending)


def _words(text: str) -> int:
    return len(text.split())


def _piece(paragraphs: list[str]) -> tuple[list[str], list[str], list[str]] | None:
    """The reply's lead, piece and closing question, or None when where the piece starts or
    ends is not clear: a short first or last paragraph that is neither the lead nor the
    question ("Sure! Here's one.", "Let me know if you'd like it more formal.")."""
    lead = paragraphs[:1] if paragraphs and _aside(paragraphs[0], ending=":") else []
    rest = paragraphs[len(lead) :]
    tail = rest[-1:] if len(rest) > 1 and _aside(rest[-1], ending="?") else []
    piece = rest[: len(rest) - len(tail)]
    if len(piece) > 1 and min(_words(piece[0]), _words(piece[-1])) <= _EDGE_MAX_WORDS:
        return None
    return lead, piece, tail


def in_a_card(text: str) -> str:
    """``text``, a reply of plain paragraphs to a prose request, with the piece in a ```copy
    card; as it was when it holds a fence, a heading, a list, a quote or a table, when the
    piece's edges are not clear, or when what is left is no piece: a question back ("What
    topic should it be on?") or a line or two (a refusal, a note)."""
    if "```" in text or _STRUCTURED.search(text):
        return text
    paragraphs = [part.strip() for part in _PARAGRAPH_BREAK.split(text.strip()) if part.strip()]
    found = _piece(paragraphs)
    if found is None:
        return text
    lead, piece, tail = found
    if not piece or sum(_words(paragraph) for paragraph in piece) < _PIECE_MIN_WORDS:
        return text
    if piece[-1].rstrip().endswith("?") or _sentences(" ".join(piece)) < _MIN_SENTENCES:
        return text
    card = "```copy\n" + "\n\n".join(piece) + "\n```"
    return "\n\n".join([*lead, card, *tail])


def settle_loose_draft(text: str, asked: str) -> str:
    """``text`` with no paragraph bold from end to end, and, when ``asked`` asks for prose,
    its piece in a card."""
    text = without_bold_paragraphs(text)
    return in_a_card(text) if writing_request_kind(asked) == "prose" else text
