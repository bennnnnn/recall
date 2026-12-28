"""No paragraph bold from end to end: plain, or on a prose request the piece's card.

The layout bolds a key phrase (``SCAN_LAYOUT``), and a piece written for the user to use goes
whole in a card (``DRAFT_CARD_RULE``, the owner, 2026-11-09). An essay chat (QA, 2026-12-11)
got its sample introduction, its conclusion and "a counterargument paragraph for my side" each
as one paragraph in bold from the first word to the last: a wall of bold, and no card to copy.

A paragraph of two sentences or more wholly in one bold span loses the bold. On a turn that
asks for prose (``writing_request_kind``) that paragraph is the piece, set apart by the model's
own bold, and goes in a ```copy card as text (no bold or italic markers), unless it declines or
talks about the ask ("Once you tell me the topic, I'll draft…"). A plain paragraph is never
carded: where a piece starts and ends in loose text is no edge the server can trust (review of
#3019: questions back, refusals and remarks were carded by every rule tried); the prompt asks
for the card there. A one-sentence line in bold (a thesis, a key phrase), a list item, a
heading, a quote, a table and a fence are left as written, but for a ```copy card on a prose
request: it shows its text as typed, so heading marks, bold and italics come off it
(``plain_copy_cards``).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from app.core.aio import settled_result
from app.modules.chat.markdown_regions import map_prose_outside_fences
from app.modules.chat.writing_turn import EMPHASIS, keeps_markdown, markdown_in_hand
from app.modules.turn_reading.coding import is_programming_turn
from app.modules.turn_reading.writing_kind import writing_request_kind
from app.services.text.draft_fences import has_draft
from app.services.text.md_fence_scan import iter_fences

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

# One bold span holding the whole paragraph, with no bold inside it.
_WHOLE_BOLD = re.compile(r"\*\*(?P<body>[^*\n](?:[^*]|\*(?!\*))*?[^*\s])\*\*")
# A sentence's end: a stop, then a space or the end (a closing quote may stand between).
# A stop before a lowercase word ("The U.S. should …") ends no sentence.
# A title's stop ("Dr. King", "St. Louis") ends none either.
_SENTENCE_END = re.compile(
    r"(?<!\bDr)(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bSt)(?<!\bJr)(?<!\bSr)(?<!\bvs)"
    r"[.!?][\"'\u201d\u2019)]?(?=\s+[^a-z\s]|\s*$)"
)
# A paragraph that is a list item, a heading, a quote or a table row.
_STRUCTURED = re.compile(r"^\s*(?:[-*+•]\s|\d{1,3}[.)]\s|#|>|\|)")
_MIN_SENTENCES = 2
# Italic around words, which a card would show as asterisks.
_ITALIC = re.compile(r"\*(?P<inner>[^\s*](?:[^*\n]*[^\s*])?)\*")
# A paragraph that talks to them about the ask rather than being the piece.
_ABOUT_THE_ASK = re.compile(
    r"\b(?:tell me|let me know|once you|send me|share (?:your|the)|give me your|"
    r"i need (?:to know|your|the)|i'll (?:draft|write)|i can (?:draft|write)|"
    r"i will (?:draft|write))\b",
    re.IGNORECASE,
)
# A paragraph that declines, said in its opening ("I'm sorry, but I can't write …").
_OPENING_CHARS = 120
_REFUSAL = re.compile(
    r"(?:sorry|i can(?:no|')t|i won't|i'm not able|i am not able|i'm unable)\b", re.IGNORECASE
)


def _whole_bold_body(paragraph: str) -> str | None:
    """The text of ``paragraph`` when it is one bold span of two sentences or more."""
    stripped = paragraph.strip()
    if _STRUCTURED.match(stripped):
        return None
    match = _WHOLE_BOLD.fullmatch(stripped)
    if match is None or len(_SENTENCE_END.findall(match["body"])) < _MIN_SENTENCES:
        return None
    return match["body"]


def _is_piece(body: str) -> bool:
    """A paragraph that is the piece: it neither declines nor talks about the ask."""
    straight = body.replace("\u2019", "'")
    return not (_REFUSAL.search(straight[:_OPENING_CHARS]) or _ABOUT_THE_ASK.search(straight))


def _words(text: str) -> int:
    return len(text.split())


def _prose_paragraphs(text: str) -> list[str]:
    """Every paragraph of ``text`` outside its fences."""
    found: list[str] = []

    def collect(prose: str) -> str:
        found.extend(re.split(r"\n[ \t]*\n", prose))
        return prose

    map_prose_outside_fences(text, collect)
    return found


def without_bold_paragraphs(text: str, *, writing: bool = False) -> str:
    """``text`` with each paragraph bold from end to end set plain, or, on a prose request
    (``writing``), in a ```copy card when it is the piece."""
    if "**" not in text:
        return text
    # The piece is the whole reply's longest paragraph, fences or not between: a bold tip or
    # question after a plain piece is shorter, and only loses its bold; one card at most
    # (review of #3019).
    longest = max((_words(part) for part in _prose_paragraphs(text)), default=0)
    carded_one = False

    def rewrite(prose: str) -> str:
        nonlocal carded_one
        paragraphs = re.split(r"(\n[ \t]*\n)", prose)
        for index in range(0, len(paragraphs), 2):
            body = _whole_bold_body(paragraphs[index])
            if body is None:
                continue
            paragraph = paragraphs[index]
            lead = paragraph[: len(paragraph) - len(paragraph.lstrip())]
            # The line ends before a fence stay: the card is its own block.
            trail = paragraph[len(paragraph.rstrip()) :]
            # Indented under a list item, a card's unindented body would end the item.
            carded = writing and not carded_one and not lead.strip("\n")
            carded = carded and _words(paragraph) == longest
            if carded and not body.rstrip().endswith("?") and _is_piece(body):
                carded_one = True
                plain = _ITALIC.sub(lambda match: match["inner"], body)
                paragraphs[index] = f"{lead}```copy\n{plain}\n```{trail}"
            else:
                paragraphs[index] = lead + body + trail
        return "".join(paragraphs)

    return map_prose_outside_fences(text, rewrite)


# A heading's marks, which a card would show as they are. One "#" before a small letter is the
# text itself: "# of guests: 40".
_HEADING_MARKS = re.compile(r"^(?:#{2,6} +(?=\S)|# +(?=[^\sa-z]))")


def _unmarked(line: str) -> str:
    """``line`` without its heading and emphasis marks, italics inside bold included."""
    line = _HEADING_MARKS.sub("", line)
    for _ in range(2):
        line = EMPHASIS.sub(lambda match: match["inner"], line)
    return line


def plain_copy_cards(text: str) -> str:
    """``text`` with no heading marks, bold or italics inside a ```copy card, which shows and copies
    them as typed: an essay's "## Introduction" is the line "Introduction". A card never
    closed may run into the reply's own prose, and stays as written."""
    out: list[str] = []
    done = 0
    for fence in iter_fences(text):
        if fence.lang != "copy" or not fence.closed:
            continue
        body = text[fence.body_start : fence.body_end]
        plain = [_unmarked(line) for line in body.split("\n")]
        out += (text[done : fence.body_start], "\n".join(plain))
        done = fence.body_end
    return "".join(out) + text[done:]


# An email's first lines, in the words the phone's card reads (docs/fixtures/email_header_labels.json).
_EMAIL_HEADERS = re.compile(
    r"\s*(?:(?:To|Para|À|An|A|Кому|Kime|प्रति|सेवा में|ለ|Gara|收件人|致|宛先|받는 사람)[ \u00a0]?:[^\n]*\n)?"
    r"(?:Subject|Asunto|Objet|Betreff|Oggetto|Assunto|Тема|Konu|विषय|ርዕስ|Dhimma|主题|件名|제목)[ \u00a0]?:[ \t]*\S",
    re.IGNORECASE,
)


def emails_in_their_card(text: str) -> str:
    """``text`` with an email the model fenced without its label in the email card: 3 of 13
    came as a plain box, with no Copy as an email or To line (2026-12-28). One left open is
    closed after this pass (``close_fences``)."""
    out: list[str] = []
    done = 0
    for fence in iter_fences(text):
        if fence.lang or not _EMAIL_HEADERS.match(text, fence.body_start):
            continue
        opened = text[done : fence.body_start].rstrip()
        out += (opened, "email\n")
        done = fence.body_start
    return "".join(out) + text[done:]


# The card each request's draft goes in; a piece the read alone calls one takes ``copy``.
_CARD_OF = {"prose": "copy", "message": "message", "social": "social", "email": "email"}


def draft_in_its_card(text: str, asked: str, *, writes: bool | None = None) -> str:
    """``text`` with the boxes the model left without a label in the card its request asks
    for: a cover letter or a text to a friend came as a plain box in 8 of 56, and a reply's
    Yes and No, or two versions, as two (2026-12-28). The read's no has the last word: "what
    does this error message for my router mean?" has the words of a message."""
    kind = writing_request_kind(asked) or ("prose" if writes else None)
    if kind is None or writes is False or is_programming_turn(asked) or has_draft(text):
        return text
    boxes = list(iter_fences(text))
    # Several boxes are drafts only for a message: a correction's "Original" is theirs.
    if any(box.lang for box in boxes) or (len(boxes) > 1 and kind != "message"):
        return text
    card = _CARD_OF.get(kind) or ("copy" if writes else None)
    if card is None:
        return text
    for box in reversed(boxes):
        text = f"{text[: box.body_start].rstrip()}{card}\n{text[box.body_start :]}"
    return text


def settle_loose_draft(text: str, asked: str, *, writes: bool | None = None) -> str:
    """``text`` with no paragraph bold from end to end: on a prose request (the read's
    ``writes``, or ``asked``'s words when it gave no answer) that paragraph is the piece's
    card, on any other turn plain. The request's copy card is plain text unless they asked for
    Markdown or gave it."""
    prose = writing_request_kind(asked) == "prose" if writes is None else writes
    settled = without_bold_paragraphs(text, writing=prose and not has_draft(text))
    return plain_copy_cards(settled) if prose and not keeps_markdown(asked) else settled


def loose_draft_pass(state: FinalizeState) -> str:
    ctx = state.ctx
    text = emails_in_their_card(state.text)
    read = settled_result(ctx.live_read)
    # No card's note went in: the words say, unless the read said no writing was asked for.
    writes = True if ctx.writes_piece else (False if read and read.writes is False else None)
    text = draft_in_its_card(text, ctx.user_message_content or "", writes=writes)
    if writes is None and markdown_in_hand(ctx):
        return without_bold_paragraphs(text)
    return settle_loose_draft(text, ctx.user_message_content or "", writes=writes)
