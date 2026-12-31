"""Play answered in kind: the slim conversation prompt, when the turn's read says so.

The owner's banter chat (2026-12-05) went through the rules of a question to answer: the
layout guide, the clarification and lookup rules, the answer photo, the clock. "Come" was
defined, "Coword" asked about, "Slap.." met with "Are you okay?", "I want to bust nuts
though" with "That's a crude way to put it". When the read calls a message play
(``decision.beside_questions.PLAY_QUESTION``) and everyday chat that asks to see nothing,
the turn's rules message drops the layout, lookup and fact rules, and the context after the
history becomes play's one hint (``prompt_constants.play.PLAY_HINT``) and only what a
conversation needs (``message_notes``): no recap, the distress rule, the Emoji line, the
language. It is rendered beside the ordinary
rules when the prompt is built (``ordinary_prompt.OrdinaryPrompt``) and taken where they would
be, so a turn that keeps every rule (numbers worked, a regenerate) keeps them here too
(``decided_turn._take_the_ordinary_prompt``). A play read after a draft is no change to it
and takes play's prompt; only a draft change this prompt cannot take keeps every rule.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.modules.chat.message_notes import for_social_response
from app.modules.chat.prompt_constants.conversation import RESPONSE_NOTES, THREAD_NOTE
from app.modules.chat.prompt_constants.play import CHECKIN_NOTES, SOCIAL_NOTES
from app.modules.chat.turn_trace import note_prompt_rule

if TYPE_CHECKING:
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep.context import StreamContext

# A picture asked for keeps the rules that place it.
_NO_PICTURE = frozenset({None, "none"})


def take_the_play_prompt(ctx: StreamContext, read: TurnDecision) -> bool:
    """Play's prompt in place of the turn's rules and context, when the read says the message
    is play and asks to see nothing; False, and the prompt unchanged, otherwise."""
    ordinary = ctx.ordinary_prompt
    if ordinary is None or read.play is not True or read.picture not in _NO_PICTURE:
        return False
    played = ordinary.apply_play(ctx.prompt_messages)
    if played is None:
        return False
    note_prompt_rule("read.play_prompt")
    ctx.prompt_messages = played
    ctx.play = True
    return True


def note_social_need(ctx: StreamContext, read: TurnDecision | None) -> None:
    """Support and limits may arise in either banter or a substantive advice request."""
    if (
        read is None
        or read.subject != "everyday"
        or read.picture not in _NO_PICTURE
        or read.work
        or ctx.server_worked
        or ctx.worked is not None
        or ctx.instant_reply
        or ctx.after_card
    ):
        return
    # Keep a writing card's instructions intact. A refusal still needs to
    # reflect the limit they expressed, without offering anything else.
    if ctx.writes_piece:
        if read.social == "boundary":
            ctx.social_note = SOCIAL_NOTES["boundary"]
            note_prompt_rule("read.social_response")
        return
    needs = []
    if read.social or read.checkin:
        # A check-in can sit alongside a full informational request.
        plain = read.social in ("repair", "boundary")
        ctx.prompt_messages = for_social_response(ctx.prompt_messages, plain=plain)
        note_prompt_rule("read.social_response")
        if read.social:
            needs.append(SOCIAL_NOTES[read.social])
        if read.checkin:
            needs.append(CHECKIN_NOTES[read.checkin])
    if ctx.prior_count:
        needs.append(THREAD_NOTE)
        note_prompt_rule("read.thread")
    if read.response and read.social not in ("repair", "boundary"):
        needs.append(RESPONSE_NOTES[read.response])
        note_prompt_rule(f"read.response.{read.response}")
    ctx.social_note = " ".join(needs) or None
