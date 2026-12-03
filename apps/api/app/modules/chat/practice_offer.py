"""A server-written answer ends on one offer: a similar problem to try. A yes takes it.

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

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from app.modules.chat.decider_read import READ_SUBJECTS
from app.services.text_normalize import collapse_ws

if TYPE_CHECKING:
    from app.modules.chat.finalize_passes import FinalizeState
    from app.modules.chat.turn_decision import TurnDecision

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
    """The read, its acceptance of the server's practice offer read as a request for
    practice: the offer is the last reply's own last line."""
    if decision is None or decision.follow != "accept" or decision.subject not in READ_SUBJECTS:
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
    from app.modules.chat.card_walk import answer_cards
    from app.modules.chat.quiz_cards import QUIZ_LANG

    ctx = state.ctx
    if state.cut_off or state.user_stopped or not state.text.strip():
        return False
    if next(answer_cards(state.text), None) is None or f"```{QUIZ_LANG}" in state.text:
        return False
    if ctx.verified_subject is not None and ctx.instant_reply:
        return True
    live = getattr(ctx, "live_read", None)
    read = settled_result(live) if live is not None else None
    if read is None or read.follow == "practice":
        return False
    return read.subject in READ_SUBJECTS and read.work is not False


def offer_practice(state: FinalizeState) -> str:
    """Finalize's pass: a server-written answer ends on the offer, in the language its worked
    layout is written in (``worked_language.layout_language``): one rule for both, so an
    English reply from a French app never ends on a French line (review of #2715)."""
    from app.modules.chat.worked_language import layout_language

    if not server_answered(state):
        return state.text
    return with_practice_offer(state.text, layout_language(state.ctx))
