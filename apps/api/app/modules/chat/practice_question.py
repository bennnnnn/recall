"""A problem to try, set as a plain question: the lesson's card is for checking a lesson.

Owner (2026-12-04): after "Want to try a similar problem?" a "yes" got the lesson's card ("Your
turn", an "Exercise 1" badge, radio options and Check answer), the quiz that checks a lesson was
understood. A tutor hands the problem over in a few words of their own, then the question, in
bold, with any choices on lines of their own, and the student answers in the chat.

So the reply opens on one short line the model writes (``FOLLOW_NOTES["practice"]``), and each
card of a practice turn is marked ``"plain": true``, as is a card set in a run of practice
(``poses_practice``, the owner, 2026-12-13). The reply is that line, its cards and what
follows the last (the server's source chips), nothing between: a model that doubted its first card
wrote "The card's marked answer is wrong, so here is the same problem with correct options." and a
second one, and ``quiz_cards`` dropped the first card but not the sentence about it (live check,
2026-12-04). A message with other requests beside the practice keeps each part: only its cards
are made plain. The phone shows each card as its
question in bold and its options lettered, one a line, with no badge, no Check answer and no
explanation.
The card stays a card: the server still solves it, holds its key (``quiz_hold``), keeps it new
(``practice_asked``) and grades the answer the student types (``card_grading``).
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

from app.modules.chat.quiz_cards import QUIZ_LANG, card_json
from app.modules.chat.quiz_hold import LEFT_OUT
from app.modules.chat.turn_prep.reading import plan_of
from app.services.text.md_fence_scan import Fence, block_end, iter_fences, map_fence_blocks

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

# The card's mark the phone reads (``lib/lesson/lessonFences.parseQuizFence``).
PLAIN = "plain"
# A heading line, or a bold line standing as one ("**Your turn**").
_HEADING = re.compile(r"^(?:#{1,6}\s|\*\*[^*\n]+\*\*:?$)")


def sets_practice_card(text: str | None) -> bool:
    """``text`` set a practice problem: a closed quiz card the server marked plain (a lesson's
    card is never marked, ``practice_question``)."""
    if not text or f"```{QUIZ_LANG}" not in text:
        return False
    for fence in iter_fences(text):
        if fence.closed and fence.lang == QUIZ_LANG:
            card, _mended = card_json(text[fence.body_start : fence.body_end])
            if card is not None and card.get(PLAIN) is True:
                return True
    return False


def plain_questions(text: str, *, plain: bool = True) -> str:
    """Each quiz card in ``text`` marked to show as a plain question, or, with ``plain``
    False, its mark taken off."""
    if f"```{QUIZ_LANG}" not in text:
        return text

    def replace(fence: Fence, body: str) -> str:
        original = text[fence.start : block_end(text, fence)]
        card, _mended = card_json(body)
        if card is None or (card.get(PLAIN) is True) == plain:
            return original
        opener = text[fence.start : fence.body_start]
        closer = text[fence.body_end : block_end(text, fence)]
        fields = {key: value for key, value in card.items() if key != PLAIN}
        marked = json.dumps({**fields, PLAIN: True} if plain else fields, ensure_ascii=False)
        return f"{opener}{fence.opener.prefix}{marked}\n{closer}"

    return map_fence_blocks(text, replace, lang=QUIZ_LANG)


def lead_and_questions(text: str) -> str:
    """A practice reply as its shape says: its lead (the first paragraph above its first card,
    headings aside), each card, one after another, and what follows the last (the server's
    source chips). A reply that answers more above its card, a worked answer (a fence) or
    sections of their own (two headings), is left whole: the message asked more than the
    practice (review of #2836). A reply with no card is left as it is, but one whose cards
    all went, which is only the line saying so."""
    blocks = [
        (fence.start, block_end(text, fence))
        for fence in iter_fences(text)
        if fence.closed and fence.lang == QUIZ_LANG
    ]
    if not blocks:
        # Every card went (``quiz_hold``): its one line says so, and a lead handing over a
        # problem that is not there goes with it.
        left_out = next((line for line in LEFT_OUT.values() if line in text), None)
        return f"{left_out}\n" if left_out else text
    above = text[: blocks[0][0]]
    lines = above.splitlines()
    headings = [line for line in lines if _HEADING.match(line.strip())]
    if "```" in above or len(headings) > 1:
        return text
    # A heading is no lead: the note asks for none, and a "### Your turn" is the lesson card's.
    prose = "\n".join(line for line in lines if not _HEADING.match(line.strip()))
    lead = next((part.strip() for part in prose.split("\n\n") if part.strip()), "")
    cards = [text[start:end].strip() for start, end in blocks]
    after = text[blocks[-1][1] :].strip()
    return "\n\n".join(part for part in [lead, *cards, after] if part) + "\n"


def poses_practice(state: FinalizeState) -> bool:
    """The reply's cards are problems to try, plain questions: the chat is in a run of
    practice, its last reply set a practice problem or offered one ("Want to try a similar
    problem?"), and the reply checks no lesson. "Do it" after three practice problems got
    "Exercise 4" with Check answer, its turn read as no practice (the owner, 2026-12-13: that
    card is for quizzes, never a question posed). Any other card keeps Check answer: a quiz
    asked in any words or language, and its next round (review 2 of #3043)."""
    from app.modules.chat.answered_window import answered_window, last_reply
    from app.modules.chat.lesson.lesson_layout import prompt_lesson_layout
    from app.modules.chat.practice_offer_line import ends_on_practice_offer
    from app.modules.turn_reading.lesson_flow import has_lesson_title
    from app.modules.turn_reading.practice import is_practice_request

    ctx = state.ctx
    last = last_reply(answered_window(ctx))
    if not (sets_practice_card(last) or ends_on_practice_offer(last)):
        return False
    asked = getattr(ctx, "user_message_content", None) or ""
    return not (
        prompt_lesson_layout(getattr(ctx, "prompt_messages", None) or []) is not None
        or has_lesson_title(state.text)
        or is_practice_request(asked)
    )


def practice_question(state: FinalizeState) -> str:
    """Pass entry: a practice turn's reply as its lead and plain questions; a card set in a
    run of practice a plain question too, and any other card unmarked. The mark is the
    server's: a lesson's card copied "plain": true from a practice card in the history and
    lost its Check answer (live chat, 2026-12-07)."""
    if not getattr(state.ctx, "practising", False):
        return plain_questions(state.text, plain=poses_practice(state))
    # A message with other requests beside the practice has each answered under its own
    # heading: only the cards are made plain (review of #2836).
    asked = getattr(state.ctx, "user_message_content", None) or ""
    if plan_of(asked, getattr(state, "settings", None)).multi:
        return plain_questions(state.text)
    return plain_questions(lead_and_questions(state.text))
