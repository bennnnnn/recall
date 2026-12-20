"""The problem a practice card is to be like, named by the server.

"convert 777777 m to cm" was answered by its card and the offer of a similar problem; the
learner's "Yes" got "Find the area under the curve y = 3x² from x = 0 to x = 2" (owner,
2026-12-07, and before). The history held the conversion, but its reply only as
"Answer: 77777700 cm", and the memory beside it said "Learning Integral: reached Lesson 1,
The Area Under a Curve": told to write a problem like "the latest problem a reply in this chat
worked or set", the model took the memory's. The server knows which problem that is, so the
practice note names it: the last practice card a reply set, else the message the last reply
that worked a problem answered, read with the messages before it when it continues one.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.modules.attachments import markers as attachment_markers
from app.modules.chat.practice_offer_line import ends_on_practice_offer
from app.modules.chat.prompt_constants.conversation import (
    PRACTISED_CARD_NOTE,
    PRACTISED_PROBLEM_NOTE,
)
from app.modules.chat.quiz_cards import QUIZ_LANG, practice_cards
from app.services.stem.answer_fence import ANSWER_FENCE_LANGS
from app.services.text.md_fence_scan import iter_fences

# A worked layout, an answer card or a practice card: a reply that worked or set a problem.
_PROBLEM_FENCES = frozenset({*ANSWER_FENCE_LANGS, "worked", QUIZ_LANG})
# Long enough for a word problem; a pasted page is cut, its start names it.
_MAX_CHARS = 600


def _works_a_problem(text: str) -> bool:
    if ends_on_practice_offer(text):
        return True
    return any(fence.lang.lower() in _PROBLEM_FENCES for fence in iter_fences(text))


def _text(row: Any) -> str:
    content = getattr(row, "content", None)
    return content.strip() if isinstance(content, str) else ""


def _asked_before(rows: Sequence[Any], index: int) -> str | None:
    """The user's message the reply at ``index`` answered; none for one that carries a photo
    or a file (stored as marker lines beside any caption; the history shows the model what
    it held), so no path or page text goes into the note."""
    for row in reversed(rows[:index]):
        if getattr(row, "role", None) == "user":
            asked = _text(row)
            if not asked or attachment_markers.without_attachment_refs(asked) != asked:
                return None
            return asked[:_MAX_CHARS]
    return None


def practised_problem_note(recent: Sequence[Any]) -> str | None:
    """The note naming the problem the last reply worked or set: its practice card's
    question, else the message it answered, read with the messages before it ("what about
    30 m/s?" continues the ball thrown at 20). None when the last reply worked or set none
    (an equation worked as plain steps after a conversion's card is the latest problem, and
    the server cannot name it: the model reads it in the history), or its message holds a
    photo or a file."""
    rows = list(recent)
    for index in range(len(rows) - 1, -1, -1):
        if getattr(rows[index], "role", None) != "assistant":
            continue
        reply = _text(rows[index])
        if not _works_a_problem(reply):
            return None
        cards = practice_cards(reply)
        if cards and (question := cards[-1].question.strip()[:_MAX_CHARS]):
            return PRACTISED_CARD_NOTE.format(problem=question)
        asked = _asked_before(rows, index)
        return PRACTISED_PROBLEM_NOTE.format(problem=asked) if asked else None
    return None
