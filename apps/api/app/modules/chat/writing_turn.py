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

import re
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


_NO_MARKDOWN = re.compile(
    r"(?:\b(?:no|not|without|avoid|never|sans|pas|sin|sem|без|ohne)|n['\u2019]t)\W+(?:\w+\W+){0,2}markdown"
)
# The user's own text, written in Markdown: a heading line; bold or italics.
_HEADING = re.compile(r"^#{1,6} +\S", re.MULTILINE)
_EMPHASIS = re.compile(r"\*\*[^\s*][^*\n]*\*\*|(?<!\w)_{1,2}[^\s_][^_\n]*_{1,2}(?!\w)")


def writes_markdown(asked: str) -> bool:
    """The text itself is Markdown: asked for in it ("an essay in Markdown, with headings"),
    or a page of theirs with headings to translate or correct."""
    lowered = asked.casefold()
    wanted = "markdown" in lowered and _NO_MARKDOWN.search(lowered) is None
    return wanted or _HEADING.search(asked) is not None


def keeps_markdown(asked: str) -> bool:
    """The text keeps its marks: it is Markdown, or their own text has bold or italics."""
    return writes_markdown(asked) or _EMPHASIS.search(asked) is not None


def writes_a_piece(ctx: StreamContext, read: TurnDecision | None, *, spoken: bool = False) -> bool:
    """The read calls the message a request for a text to copy, and no server path answered
    it, worked its numbers or lays out its working. Never on a spoken turn, whose voice says
    no card, or on a "Continue", which goes on with the cut-off text where it stopped."""
    if spoken or read is None or read.writes is not True:
        return False
    if resumes_a_cut_off_reply(ctx.user_message_content, ctx.recent_messages, asked=read.resumes):
        return False
    worked = ctx.server_worked or ctx.worked is not None or ctx.solver_unverified
    return ctx.instant_reply is None and not worked


def put_the_piece_in_a_card(
    ctx: StreamContext, read: TurnDecision | None, settings: Settings
) -> bool:
    """The card's note beside the message, and the turn marked (``writes_piece``) for
    finalize. True when the message asks for something else beside the piece, which keeps its
    own layout. A text that is Markdown gets no note: a card shows plain text, and the
    phone draws a card holding headings as the reply's own text."""
    if not writes_a_piece(ctx, read, spoken=settings.spoken_turn):
        return False
    ctx.writes_piece = True
    asked = ctx.user_message_content or ""
    several = plan_of(asked, settings).several_requests
    if writing_request_kind(asked) not in _OWN_RULES and not writes_markdown(asked):
        note_prompt_rule("read.writing_card")
        note = writing_card_note(own_marks=keeps_markdown(asked), several=several)
        ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, note)
    return several
