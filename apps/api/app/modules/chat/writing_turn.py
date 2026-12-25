"""The copy card, when the turn's read says the message asks for a piece of writing.

"A thesis comes in a draft card, and so does anything the user would copy" (the owner,
2026-11-09), like ChatGPT (2026-12-24: "still write me a thesis doesn't use a card"). A word
list picked the card (``turn_reading.writing_kind``): a thesis, a report, a speech, a summary
and most languages' words for them were not on it, and those turns got everyday chat's rules,
where the card is one clause among many, and came as loose text. The read decides (``layout_questions.WRITING_QUESTION``, asked in the
steps question's call), and its note goes beside the message, after the prompt was built, as
the steps card's does (``steps_turn``). No read in time, and the word list's rules stand.

An email, a message and a social post the words name keep their own rules, which say their
card and ask what an empty request should say.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt_constants.writing import WRITING_CARD_NOTE
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.turn_reading.writing_kind import writing_request_kind

if TYPE_CHECKING:
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep.context import StreamContext

_OWN_RULES = frozenset({"email", "message", "social"})


def writes_a_piece(ctx: StreamContext, read: TurnDecision | None) -> bool:
    """The read calls the message a request for a text to copy, and no server path answered
    it or worked its numbers."""
    if read is None or read.writes is not True or ctx.play:
        return False
    return ctx.instant_reply is None and not ctx.server_worked


def put_the_piece_in_a_card(ctx: StreamContext, read: TurnDecision | None) -> None:
    """The card's note beside the message, and the turn marked (``writes_piece``) for
    finalize. It takes no steps card and no name links: the text is the user's to use."""
    if not writes_a_piece(ctx, read):
        return
    ctx.writes_piece = True
    if writing_request_kind(ctx.user_message_content or "") in _OWN_RULES:
        return
    note_prompt_rule("read.writing_card")
    ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, WRITING_CARD_NOTE)
