"""A worked school answer ends on one offer: a similar problem to try. A yes takes it.

Not after a no (the read's "decline") or while the chat is practising or was just offered it
(a card, or the offer, in one of its last three replies; a card, or an offer taken (a plain
card set after it), no longer, once the read says a message stands alone, a new problem): the
offer again was a nag (leo#2,
#13; 2026-12-03; jordan#27, #129, #150, 2026-12-06).

Physics QA round 2 (2026-12-02): a kinetic energy question answered by its solver, Given to
the card, ended on the card; the student's "yes" then got "You're welcome.", as a yes after
a reply that offered nothing reads as thanks. A tutor ends a worked answer on what comes
next. So a reply the server wrote whole (a subject's verified answer, ``direct_reply``) ends
on one short line offering a similar problem to try, in the reply's language, under every
picture the turn adds.

A yes to that line is practice: the turn's read calls it an acceptance of the last reply's
offer, and the offer is this server line, read back word for word (the server's own line,
never the user's words), so the turn is answered as "give me a similar one" is
(``FOLLOW_NOTES["practice"]``): one new problem as a practice card, nothing worked out and no
picture of the earlier problem.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from app.modules.chat.continuation_subject import is_new_problem_request
from app.modules.chat.decision.decider_read import READ_SUBJECTS
from app.modules.chat.decision.follow_kinds import stands_alone
from app.modules.chat.practice_offer_line import (
    ends_on_practice_offer,
    practice_offer,
)
from app.modules.chat.practice_question import sets_practice_card
from app.services.stem.question_form import asks_answer_only
from app.services.text.md_fence_scan import without_fences

if TYPE_CHECKING:
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.finalize.finalize_passes import FinalizeState


def with_practice_offer(text: str, language: str) -> str:
    """``text`` ending on the offer, once."""
    if ends_on_practice_offer(text):
        return text
    return f"{text.rstrip()}\n\n{practice_offer(language)}\n"


def taken_offer(
    decision: TurnDecision | None, recent: Sequence[Any] | None, text: str = ""
) -> TurnDecision | None:
    """The read as the turn takes it: an acceptance of the server's practice offer (the
    last reply's own last line), or a bare yes (``text``: "yes", "sure") after the practice
    problem the last reply set, which asks for another (QA chat, 2026-12-10: the second of
    three yeses, read as accept, lost its plain mark and showed the lesson's card; "ok let me
    try" is no such yes), is a request for practice, and practice outside maths,
    physics and chemistry is a change ("write another one" after an email), so every check
    of the read sees one follow (review of #2715)."""
    if decision is None:
        return decision
    if decision.follow == "practice" and decision.subject not in READ_SUBJECTS:
        return decision.model_copy(update={"follow": "change"})
    if decision.follow != "accept" or decision.subject not in READ_SUBJECTS:
        return decision
    last = next(
        (
            getattr(row, "content", None)
            for row in reversed(list(recent or []))
            if getattr(row, "role", None) == "assistant"
        ),
        None,
    )
    if not isinstance(last, str):
        return decision
    if not (ends_on_practice_offer(last) or (sets_practice_card(last) and _yes(text))):
        return decision
    return decision.model_copy(update={"follow": "practice"})


# A yes to another problem after a card: a bare "ok" or "k" acknowledges the card the
# student is about to work, never a yes to another (review of #3001). "yap" after a card was
# read as accept and lost the card's plain mark (QA chat, 2026-12-11): the yes family as
# people type it, and any ask for a new problem chat already reads as one ("another one", "a
# harder one", "give me another"; ``continuation_subject.is_new_problem_request``).
_YES = re.compile(
    r"^(?:ye+s+|ye+a*h*|ya+[psh]*|yep+|yup+|sure(?: thing)?)"
    r"(?:[,!.]?\s+(?:please|pls|plz))?[!?.… ]*$",
    re.IGNORECASE,
)


def _yes(text: str) -> bool:
    return _YES.match(" ".join(text.split())) is not None or is_new_problem_request(text)


def practises(decision: TurnDecision | None) -> bool:
    """The read says the message asks for a problem like the last one to try, in maths,
    physics or chemistry: it gets a practice card, no working and no picture."""
    return (
        decision is not None and decision.follow == "practice" and decision.subject in READ_SUBJECTS
    )


def server_answered(state: FinalizeState) -> bool:
    """The reply works a maths, physics or chemistry problem to a result in a card: the
    server's verified answer, or the model's worked one (a urea's percent of nitrogen, worked
    by the model, ended on its card, and "yes" got "You're welcome."; chemistry QA round 2,
    u11). A structure drawn or a curve graphed poses no problem to try again, and a reply
    that already sets practice (a lesson's card, a practice turn's) needs no offer (review of
    #2715)."""
    from app.core.aio import settled_result
    from app.modules.chat.practice_asked_for import poses_its_own_problem
    from app.modules.chat.quiz_cards import QUIZ_LANG
    from app.modules.chat.worked.card_walk import answer_cards

    ctx = state.ctx
    if state.cut_off or state.user_stopped or not state.text.strip():
        return False
    cards = list(answer_cards(state.text))
    if not cards or f"```{QUIZ_LANG}" in state.text:
        return False
    # The reply ends on an offer of its own ("Want me to plot it?"): a second would take its
    # yes (review of #2715).
    after = without_fences(state.text[cards[-1].fence.end :]).strip()
    if after.rstrip("*_ ").endswith("?"):
        return False
    live = getattr(ctx, "live_read", None)
    read = settled_result(live) if live is not None else None
    # Declined ("nah im good. how long is it in the air tho"), already practising or just
    # offered it: the offer again was a nag (leo#2, #13; 2026-12-03; jordan#27, 2026-12-06).
    if (read is not None and read.follow == "decline") or practising(ctx):
        return False
    if ctx.verified_subject is not None and ctx.instant_reply:
        return True
    # A yes to practice gets a card, no offer; a problem of the message's own read as one
    # (p-a#32, m-b#78, 2026-12-03) is answered, and offered once no untaken offer is among the
    # last three replies and no card is either, or the message stands alone (``practising``).
    if read is None or (read.follow == "practice" and not poses_its_own_problem(ctx)):
        return False
    return read.subject in READ_SUBJECTS and read.work is not False


# How many of the chat's last replies a practice card or the offer in one of keeps the
# offer away.
_PRACTISED_REPLIES = 3


def practising(ctx: Any) -> bool:
    """The chat is practising already, or was just offered it: one of its last few replies
    set a practice card or ended on the offer. The offer stands until it is taken, turned
    down or three replies old: "no im good" and the next worked answer offered again
    (jordan#26-27), and a question on about the last problem, the offer left untaken, got
    it under every answer (jordan#128-129, #149-150; round-2 chat test, 2026-12-06). A
    yes to it sets a card, which keeps it away too, until the read says a message stands
    alone (a new problem, never an answer to the card): "solve 2x^2 - 8x + 6 = 0" after three
    physics cards ended on its card with no offer, and its yes got a fourth physics card (QA
    chat, 2026-12-10). An offer in the window still keeps it away unless it was taken (a
    later reply in the window set a card): a physics problem after a taken maths offer and its
    two cards got no offer, and its yes lost the cards' plain mark (QA chat, 2026-12-10)."""
    from app.modules.chat.answered_window import answered_window
    from app.modules.chat.quiz_cards import practice_cards

    # A regenerate's window ends on the reply being redone: no reply of the chat's.
    replies = [
        content
        for message in reversed(answered_window(ctx))
        if getattr(message, "role", None) == "assistant"
        and isinstance(content := getattr(message, "content", None), str)
    ][:_PRACTISED_REPLIES]
    # Newest first: an offer is taken when a reply after it (nearer the start) set the plain
    # card a yes to it gets; a lesson's card marks nothing taken (review of #3003).
    taken_by = [sets_practice_card(reply) for reply in replies]
    if any(
        ends_on_practice_offer(reply) and not any(taken_by[:at]) for at, reply in enumerate(replies)
    ):
        return True
    return any(practice_cards(reply) for reply in replies) and not stands_alone(ctx)


def offer_practice(state: FinalizeState) -> str:
    """Finalize's pass: a server-written answer ends on the offer, in the language its worked
    layout is written in (``worked_language.layout_language``): one rule for both, so an
    English reply from a French app never ends on a French line (review of #2715)."""
    from app.modules.chat.reply_language import plain_language
    from app.modules.chat.worked.worked_language import layout_language

    if state.open_questions or asks_answer_only(state.ctx.user_message_content or ""):
        return state.text
    if not server_answered(state):
        return state.text
    # The reply's own prose says its language when no worked block names it ("¿Cuál es la
    # energía…?" answered in Spanish; review of #2715).
    prose = "\n".join(
        line
        for line in without_fences(state.text).splitlines()
        if not re.fullmatch(r"\s*\*\*[^*]+\*\*\s*", line)  # a heading the layout writes
    )
    language = plain_language(prose) or layout_language(state.ctx)
    return with_practice_offer(state.text, language)


def follow_note(ctx: Any, follow: str | None) -> str | None:
    """The read's follow note for the message, and, beside a reaction to the practice card
    the last reply set ("ok"), that the problem stays theirs (``OPEN_PROBLEM_NOTE``)."""
    from app.modules.chat.answered_window import answered_window
    from app.modules.chat.prompt_constants.conversation import FOLLOW_NOTES, OPEN_PROBLEM_NOTE

    note = FOLLOW_NOTES.get(follow or "")
    if follow != "react" or note is None:
        return note
    last = next(
        (
            getattr(row, "content", None)
            for row in reversed(answered_window(ctx))
            if getattr(row, "role", None) == "assistant"
        ),
        None,
    )
    return (
        f"{note} {OPEN_PROBLEM_NOTE}"
        if isinstance(last, str) and sets_practice_card(last)
        else note
    )
