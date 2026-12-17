"""A practice problem's working, asked for, is laid out as the chat first worked a problem.

The owner's chat (Simulator, 2026-12-15): a cyclist's average speed worked Given to its answer
card, "Yes" to a similar problem (a bus, 180 km in 4 hours), "D" graded "Correct!", then "Show
me how" got "Here's the same answer, said the plain way: … Want to see it worked out on a
card?". The read called the line "explain", whose note asks the last reply said again
"shorter, plainer and in other words" (``FOLLOW_NOTES``); nothing solved the bus (the posed
read looks for a problem only in the exchange before the line, and the grade there states
none), so nothing laid it out. The owner's rule (2026-12-13 for a wrong answer, #3043;
widened 2026-12-15): working shown for a practice problem follows the chat's first working,
the same Given, Required, formula, Substitution and answer card with the practice numbers;
never prose, never an offer to show it on a card. Right after the card, after a right
answer or a wrong one.

So while a practice problem is open (``practice_open``), the turn's read is asked whether the
message asks to see it worked out, in any words or language; with no answer to that, its
follow says so ("explain" or "solve"). When the read says so of a maths, physics or chemistry
problem, the turn is that problem, as if typed (``turn_prep.augment``): the server solves it,
and its reply is the server's own layout where it writes one, as the first problem's was
(``instant_by_read`` keeps it), or the model presents the solve, or lays a calculation
nothing verified out in a ```worked block, told to follow the first working
(``SHOW_PRACTICE_WORKING``) in place of the explain note, the "how" hints and the follow-up
note. A right answer alone stays a short verdict, and a yes to the next offer a plain
practice question: the read says neither asks to see the working.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.core.aio import settled_result
from app.core.readings import LIVE_READ, kept_for_turn
from app.modules.chat.answered_window import answered_window
from app.modules.chat.decision.decider_read import READ_SUBJECTS
from app.modules.chat.practice_open import open_practice_card
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt.prompt_repeats import without_part
from app.modules.chat.prompt_constants.practice import SHOW_PRACTICE_WORKING
from app.modules.chat.prompt_constants.reply_missed import REPLY_HOW_HINT, REPLY_MISSED_HINT
from app.modules.chat.turn_trace import note_prompt_rule

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep.context import StreamContext

# The follows that ask a problem worked or explained, when the read's own question is unanswered.
_ASKS_IT = frozenset({"explain", "solve"})
# The hints that ask a "how" or a missed reply answered briefly, in plain words.
_TALK_HINTS = (REPLY_HOW_HINT, REPLY_MISSED_HINT)


def asks_the_working(decision: TurnDecision | None) -> bool:
    """The read says the message asks to see the open practice problem worked out: its own
    question's yes, else its follow; a maths, physics or chemistry turn, no picture asked."""
    if decision is None or decision.subject not in READ_SUBJECTS:
        return False
    if decision.picture not in (None, "none"):
        return False
    if decision.shows_working is not None:
        return decision.shows_working
    return decision.follow in _ASKS_IT


@dataclass(frozen=True)
class PracticeWorking:
    problem: str
    plain: bool


async def practice_to_show(settings: Settings, recent: Sequence[Any]) -> PracticeWorking | None:
    """The open practice problem's question when the turn's read, waited for at most its own
    budget, says the message asks to see it worked out; None otherwise (no problem open, no
    read, a late one, or another ask)."""
    card = open_practice_card(recent)
    if card is None or not card.question.strip():
        return None
    read = kept_for_turn(LIVE_READ)
    if not isinstance(read, asyncio.Future):
        return None
    await asyncio.wait([read], timeout=settings.live_read_timeout_seconds)
    decision = settled_result(read)
    if decision is None or not asks_the_working(decision):
        return None
    return PracticeWorking(card.question, plain=decision.plain_working is True)


def shows_the_practice(ctx: StreamContext) -> bool:
    """The turn is the open practice problem, as if typed: its line asked to see it worked."""
    problem = getattr(ctx, "followup_problem", None)
    if not problem or not asks_the_working(settled_result(getattr(ctx, "live_read", None))):
        return False
    card = open_practice_card(answered_window(ctx))
    return card is not None and card.question == problem


def work_the_practice(ctx: StreamContext) -> bool:
    """On such a turn, the note asking for the first working's layout, beside the message, in
    place of the hints that ask a "how" answered briefly; False on any other turn."""
    problem = getattr(ctx, "followup_problem", None)
    if not problem or not shows_the_practice(ctx):
        return False
    note_prompt_rule("read.practice_worked")
    messages: list[dict[str, Any]] = []
    for message in ctx.prompt_messages:
        content = message.get("content")
        if message.get("role") == "system" and isinstance(content, str):
            for hint in _TALK_HINTS:
                content = without_part(content, hint)
            if not content.strip():
                continue
            message = {**message, "content": content}
        messages.append(message)
    note = SHOW_PRACTICE_WORKING.format(problem=" ".join(problem.split()).replace('"', "'"))
    ctx.prompt_messages = inject_before_last_user(messages, note)
    return True
