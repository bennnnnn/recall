"""The copy card, when the turn's read says the message asks for a piece of writing.

"A thesis comes in a draft card, and so does anything the user would copy" (the owner,
2026-11-09), like ChatGPT (2026-12-24: "still write me a thesis doesn't use a card"). A word
list picked the card (``turn_reading.writing_kind``): a thesis, a report, a speech, a summary
and most languages' words for them were not on it, and those turns got everyday chat's rules,
where the card is one clause among many, and came as loose text. The read decides
(``layout_questions.WRITING_QUESTION``, asked in the steps question's call, or by itself in a
lesson), and its note goes beside the message, after the prompt was built, as the steps card's
does (``steps_turn``). No read in time, and the word list's rules stand.

An email, a message and a social post the words name keep their own rules, which say their
card and ask what an empty request should say.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.modules.chat.model_routing.thinking import resumes_a_cut_off_reply
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt_constants.writing import writing_card_note
from app.modules.chat.turn_prep.reading import plan_of
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.turn_reading.writing_kind import writing_request_kind

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep.context import StreamContext

_OWN_RULES = frozenset({"email", "message", "social"})


def asks_for_markdown(asked: str) -> bool:
    """They want the text's Markdown itself ("an essay in Markdown, with headings")."""
    return "markdown" in asked.casefold()


def writes_a_piece(ctx: StreamContext, read: TurnDecision | None, *, spoken: bool = False) -> bool:
    """The read calls the message a request for a text to copy, and no server path answered
    it or worked its numbers. Never on a spoken turn, whose voice says no card, on one the
    words alone answer as play (its prompt has no card), or on a "Continue", which goes on
    with the cut-off text where it stopped."""
    if spoken or read is None or read.writes is not True or ctx.play:
        return False
    if resumes_a_cut_off_reply(ctx.user_message_content, ctx.recent_messages, asked=read.resumes):
        return False
    return ctx.instant_reply is None and not ctx.server_worked


def put_the_piece_in_a_card(
    ctx: StreamContext, read: TurnDecision | None, settings: Settings
) -> bool:
    """The card's note beside the message, and the turn marked (``writes_piece``) for
    finalize. True when the message asks for something else beside the piece, which keeps its
    own layout."""
    if not writes_a_piece(ctx, read, spoken=settings.spoken_turn):
        return False
    ctx.writes_piece = True
    asked = ctx.user_message_content or ""
    several = plan_of(asked, settings).several_requests
    if writing_request_kind(asked) not in _OWN_RULES:
        note_prompt_rule("read.writing_card")
        note = writing_card_note(markdown=asks_for_markdown(asked), several=several)
        ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, note)
    return several
