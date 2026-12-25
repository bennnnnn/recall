"""The student's own answer beside a question the reply works out: graded, in one line.

The STEM round (2026-12-06): a question sent with the student's own result ("… Find the 20th
term and the sum of the first 20 terms. I got 83 for the 20th term", "Find the area under
y = 3x² from x = 1 to x = 3. I got 27, is that right?") or as their own working ("triangle
base 10 cm height 6 cm. area = 10 x 6 = 60 cm^2 right?", "moment = 20/0.5 = 40 Nm") got the
working and its card, and no word on theirs: the student had to ask "so was mine right?"
(lena#48, #68, #73; ravi#22, #55, #95). The worked contract said where that verdict goes, deep
in its rules, and a verified solve's prompt said nothing; the follow-up note that asks for a
check stands aside on a turn that lays out a calculation.

So on every turn that lays a calculation out, a server solve's or the model's own ```worked
block, one note beside the message asks for that line when the message holds an answer of
theirs, and for none when it does not: the model reads the message, as the read does, with no
word rule. A card's answer is graded by its own note (``card_grading``), and lays nothing
out; a posed question's key (``posed_answer``) may sit beside a working line of theirs too,
and the note grades that line on its values, as the key does.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.modules.chat.figure_turn import shows_it
from app.modules.chat.practice_offer import practises
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt_constants.worked import POINTS_BACK_NOTE, THEIR_ANSWER_NOTE
from app.modules.chat.turn_trace import note_prompt_rule

if TYPE_CHECKING:
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep.context import StreamContext


def note_their_answer(ctx: StreamContext, read: TurnDecision | None) -> None:
    """``THEIR_ANSWER_NOTE`` beside a message whose reply lays a calculation out: a verified
    solve's or the ```worked contract's. Not on an instant reply, which the server writes, nor
    on a request to see the problem or to practise, which works nothing out."""
    if ctx.instant_reply or (ctx.worked is None and ctx.verified_subject is None):
        return
    if shows_it(read) or practises(read):
        return
    note_prompt_rule("their_answer")
    ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, THEIR_ANSWER_NOTE)


def note_what_it_points_at(ctx: StreamContext) -> None:
    """``POINTS_BACK_NOTE`` beside a chemistry calculation no solver worked, in a chat with
    earlier turns: "how many grams of NaCl from 10 g of it"."""
    unsolved = ctx.worked is not None and ctx.verified_subject is None
    # The last of these is the message itself.
    earlier = len(ctx.recent_messages or []) > 1
    if ctx.instant_reply or not (unsolved and earlier and ctx.routed_subject == "chemistry"):
        return
    note_prompt_rule("points_back")
    ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, POINTS_BACK_NOTE)
