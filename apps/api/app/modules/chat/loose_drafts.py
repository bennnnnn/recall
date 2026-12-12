"""A written piece in its card, and no paragraph bold from end to end.

The layout bolds a key phrase (``SCAN_LAYOUT``), and a piece written for the user to use goes
whole in a card (``DRAFT_CARD_RULE``, the owner, 2026-11-09). An essay chat (QA, 2026-12-11)
got its sample introduction, its conclusion and "a counterargument paragraph for my side" each
as one paragraph in bold from the first word to the last, and "give me a body paragraph about
connection", read as the prose request it is, as a loose paragraph: the prose hint asks for the
card, and HY4 Flash left it out.

A paragraph of two sentences or more wholly in one bold span loses the bold, on any turn. On a
turn that asks for prose (``writing_request_kind``), a reply of plain paragraphs, with no card,
heading, list, quote or table, and whose piece is one paragraph, puts that paragraph in a
```copy card, as text with no bold or italic markers, a short lead ending in ":" and a closing
question left outside it. Any other shape (several paragraphs, a remark before or after), and a
paragraph that is no piece (a question back, a refusal, a line or two), is left as written: no
edge the server can trust (review of #3019).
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
# Bold or italic around words, which a card would show as asterisks.
_EMPHASIS = re.compile(r"(\*\*|\*)(?P<inner>[^\s*](?:[^*\n]*[^\s*])?)\1")
# A paragraph that talks to them about the ask rather than being the piece: "To write a
# strong one, I need your topic… Once you tell me, I'll draft it" (review of #3019).
_ABOUT_THE_ASK = re.compile(
    r"\b(?:tell me|let me know|once you|send me|share (?:your|the)|i need (?:to know|your|the)|"
    r"i'll (?:draft|write)|i can (?:draft|write))\b",
    re.IGNORECASE,
)
# A paragraph that declines rather than writes, said in its opening ("I'm sorry, but I can't
# write your whole essay…", a curly apostrophe straightened; review of #3019).
_OPENING_CHARS = 120
_REFUSAL = re.compile(
    r"(?:sorry|i can(?:no|')t|i won't|i'm not able|i am not able|i'm unable)\b", re.IGNORECASE
)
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


def _piece(paragraphs: list[str]) -> str | None:
    """The one paragraph that is the piece, between an optional lead ending in ":" and an
    optional closing question; None for any other shape. A reply of several paragraphs, or
    with a remark before or after its piece ("Sure! Here's one.", "This uses a clear topic
    sentence…"), has no edge the server can trust, and is left as written."""
    lead = 1 if paragraphs and _aside(paragraphs[0], ending=":") else 0
    rest = paragraphs[lead:]
    if len(rest) == 2 and _aside(rest[1], ending="?"):
        rest = rest[:1]
    return rest[0] if len(rest) == 1 else None


def _plain(piece: str) -> str:
    """The piece as a card shows it: as text, so with no bold or italic markers."""
    return _EMPHASIS.sub(lambda match: match["inner"], piece)


def in_a_card(text: str) -> str:
    """``text``, a reply to a prose request whose piece is one plain paragraph, with that
    paragraph in a ```copy card; as it was when it holds a fence, a heading, a list, a quote
    or a table, when it is not that shape, or when the paragraph is no piece: a question
    back ("What topic should it be on?"), a line or two, or a refusal ("I can't write your
    whole essay…")."""
    if "```" in text or _STRUCTURED.search(text):
        return text
    paragraphs = [part.strip() for part in _PARAGRAPH_BREAK.split(text.strip()) if part.strip()]
    piece = _piece(paragraphs)
    if piece is None or _words(piece) < _PIECE_MIN_WORDS or piece.endswith("?"):
        return text
    opening = piece[:_OPENING_CHARS].replace("\u2019", "'")
    if _sentences(piece) < _MIN_SENTENCES or _REFUSAL.search(opening):
        return text
    if _ABOUT_THE_ASK.search(piece.replace("\u2019", "'")):
        return text
    return text.replace(piece, f"```copy\n{_plain(piece)}\n```", 1)


def settle_loose_draft(text: str, asked: str) -> str:
    """``text`` with no paragraph bold from end to end, and, when ``asked`` asks for prose,
    its piece in a card."""
    text = without_bold_paragraphs(text)
    return in_a_card(text) if writing_request_kind(asked) == "prose" else text
