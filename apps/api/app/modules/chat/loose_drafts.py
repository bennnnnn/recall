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
":" and a closing question left outside it.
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
    return len(paragraph.split()) <= _ASIDE_MAX_WORDS and paragraph.rstrip().endswith(ending)


def in_a_card(text: str) -> str:
    """``text``, a reply of plain paragraphs to a prose request, with the piece in a ```copy
    card; as it was when it holds a fence, a heading, a list, a quote or a table."""
    if "```" in text or _STRUCTURED.search(text):
        return text
    paragraphs = [part.strip() for part in _PARAGRAPH_BREAK.split(text.strip()) if part.strip()]
    lead = paragraphs[:1] if paragraphs and _aside(paragraphs[0], ending=":") else []
    rest = paragraphs[len(lead) :]
    tail = rest[-1:] if len(rest) > 1 and _aside(rest[-1], ending="?") else []
    piece = rest[: len(rest) - len(tail)]
    if not piece or sum(_sentences(paragraph) for paragraph in piece) < _MIN_SENTENCES:
        return text
    card = "```copy\n" + "\n\n".join(piece) + "\n```"
    return "\n\n".join([*lead, card, *tail])


def settle_loose_draft(text: str, asked: str) -> str:
    """``text`` with no paragraph bold from end to end, and, when ``asked`` asks for prose,
    its piece in a card."""
    text = without_bold_paragraphs(text)
    return in_a_card(text) if writing_request_kind(asked) == "prose" else text
