"""A worked school answer ends on one offer: a similar problem to try. A yes takes it.

Not after a no (the read's "decline") or while the chat is practising (a card in one of its
last three replies): the offer again was a nag (leo#2, #13; 2026-12-03).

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

from app.modules.chat.decision.decider_read import READ_SUBJECTS
from app.services.text.md_fence_scan import without_fences
from app.services.text.text_normalize import collapse_ws

if TYPE_CHECKING:
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.finalize.finalize_passes import FinalizeState

OFFERS: dict[str, str] = {
    "en": "Want to try a similar problem?",
    "es": "¿Quieres intentar un problema parecido?",
    "fr": "Tu veux essayer un problème similaire ?",
    "pt": "Quer tentar um problema parecido?",
    "tr": "Benzer bir problem denemek ister misin?",
    "ru": "Хочешь попробовать похожую задачу?",
    "am": "ተመሳሳይ ጥያቄ መሞከር ትፈልጋለህ?",
    "hi": "क्या आप एक मिलता-जुलता सवाल हल करना चाहेंगे?",
}
_KNOWN = frozenset(collapse_ws(line) for line in OFFERS.values())


def practice_offer(language: str) -> str:
    """The offer in ``language`` (English for one the app lacks)."""
    return OFFERS.get(language, OFFERS["en"])


def ends_on_practice_offer(reply: str | None) -> bool:
    """The reply's last line is the server's offer of a similar problem, in any language."""
    if not reply:
        return False
    lines = [line for line in reply.strip().splitlines() if line.strip()]
    return bool(lines) and collapse_ws(lines[-1]) in _KNOWN


def with_practice_offer(text: str, language: str) -> str:
    """``text`` ending on the offer, once."""
    if ends_on_practice_offer(text):
        return text
    return f"{text.rstrip()}\n\n{practice_offer(language)}\n"


def taken_offer(decision: TurnDecision | None, recent: Sequence[Any] | None) -> TurnDecision | None:
    """The read as the turn takes it: an acceptance of the server's practice offer (the
    last reply's own last line) is a request for practice, and practice outside maths,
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
    if not isinstance(last, str) or not ends_on_practice_offer(last):
        return decision
    return decision.model_copy(update={"follow": "practice"})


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
    # Declined ("nah im good. how long is it in the air tho") or already practising: the
    # offer again was a nag (leo#2, #13; 2026-12-03).
    if (read is not None and read.follow == "decline") or practising(ctx):
        return False
    if ctx.verified_subject is not None and ctx.instant_reply:
        return True
    # A yes to practice gets a card, no offer; a problem of the message's own read as one
    # (after the last offer: p-a#32, m-b#78, 2026-12-03) is answered, and offered.
    if read is None or (read.follow == "practice" and not poses_its_own_problem(ctx)):
        return False
    return read.subject in READ_SUBJECTS and read.work is not False


# How many of the chat's last replies a practice card in one of keeps the offer away.
_PRACTISED_REPLIES = 3


def practising(ctx: Any) -> bool:
    """The chat is practising already: one of its last few replies set a practice card."""
    from app.modules.chat.quiz_cards import practice_cards

    backup = getattr(ctx, "regenerate_backup", None)
    redoing = getattr(backup, "message_id", None)
    replies = [
        content
        for message in reversed(list(getattr(ctx, "recent_messages", None) or []))
        if getattr(message, "role", None) == "assistant"
        # A regenerate's window ends on the reply being redone: no reply of the chat's.
        and (redoing is None or getattr(message, "id", None) != redoing)
        and isinstance(content := getattr(message, "content", None), str)
    ][:_PRACTISED_REPLIES]
    return any(practice_cards(reply) for reply in replies)


def offer_practice(state: FinalizeState) -> str:
    """Finalize's pass: a server-written answer ends on the offer, in the language its worked
    layout is written in (``worked_language.layout_language``): one rule for both, so an
    English reply from a French app never ends on a French line (review of #2715)."""
    from app.modules.chat.reply_language import plain_language
    from app.modules.chat.worked.worked_language import layout_language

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
