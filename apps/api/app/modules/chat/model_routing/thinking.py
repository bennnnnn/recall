"""How hard a turn should think: off, hard, or escalate.

Thinking costs time and output tokens, so an ordinary question gets none. A
genuinely hard question gets the cheapest level that thinks (``message_needs
_thinking``). One level more only when the user pushes back on the answer
before ("that's wrong", "try again", "that's not what I asked") or regenerates it. The
catalog turns each level into a value the model supports.

How hard a question is, is the turn's read's answer (``chat.decision.turn_decision``'s effort)
when it answers in time (``chat.decision.decided_turn``): the word rules (a length, a code fence,
trigger words, the subject lanes) are a rough fallback (2026-11-09), and an easy textbook problem
thinks no more whatever its parts (owner, 2026-12-03). With no answer, they still decide, here.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.core.config import Settings
from app.gateways.reasoning import EFFORTS, ThinkingLevel, thinking_value
from app.models import model_catalog
from app.modules.chat.model_routing.route import message_needs_thinking
from app.modules.chat.model_routing.signals import is_answer_dispute
from app.modules.turn_reading.length import MANY_PARTS, asked_parts


def thinks_through_parts(content: str | None) -> bool:
    """False for a message with more separate asks than one reply holds in full
    (``turn_reading.length.MANY_PARTS``): its working is the reply, part by part. Thinking
    on all of them first never ended: a 20-part question took DeepSeek, Qwen and GLM each to
    the whole output budget (8,192 to 24,576 tokens) with no answer (probes, 2026-11-18)."""
    return asked_parts(content) < MANY_PARTS


def follows_a_cut_off_reply(rows: Sequence[Any] | None) -> bool:
    """The newest reply ran out of room (saved ``completion`` "interrupted"), with at most
    this turn's message after it: going on writes the rest, with no thinking pass over the
    whole problem again (a "Continue" after the 20-part reply thought for 65 s, 2026-11-18)."""
    tail = list(rows or ())[-2:]
    reply = next((row for row in reversed(tail) if getattr(row, "role", None) == "assistant"), None)
    return reply is not None and getattr(reply, "completion", None) == "interrupted"


def resumes_a_cut_off_reply(
    content: str | None, rows: Sequence[Any] | None, *, asked: bool | None = None
) -> bool:
    """The message goes on with a reply cut off before its end: only that one skips the
    thinking pass. A new question after a cut (a dropped connection, then "Prove that √2 is
    irrational") thinks as any turn would (review). ``asked``: the read's answer, in any words
    or language (``TurnDecision.resumes``); with none, the resume phrases decide
    (``is_resume_request``: the phone's Continue button sends "Continue")."""
    if not follows_a_cut_off_reply(rows):
        return False
    if asked is not None:
        return asked
    from app.modules.chat.continuation_subject import is_resume_request

    return is_resume_request(content)


def thinking_level(
    content: str,
    *,
    prior_user: str | None = None,
    prior_model: str | None = None,
    lesson_active: bool = False,
    regenerate: bool = False,
    resumes_cut_off: bool = False,
    settings: Settings | None = None,
) -> ThinkingLevel:
    """The word rules' thinking level for this turn; escalation needs an answer to dispute.
    A message in more parts than a reply holds, or one going on with a reply cut off, never thinks
    first, a regenerate included: that thinking is what ran out of room."""
    if resumes_cut_off or not thinks_through_parts(content):
        return "off"
    if regenerate or (prior_user and is_answer_dispute(content)):
        return "escalate"
    hard = message_needs_thinking(
        content,
        prior_user=prior_user,
        prior_model=prior_model,
        lesson_active=lesson_active,
        settings=settings,
    )
    if hard:
        return "hard"
    return "off" if lesson_active else "light"  # a lesson under way keeps its steps quick


def thinks_on_escalate(alias: str) -> bool:
    """The model reasons at the "escalate" level: its catalog names an effort for it."""
    value = thinking_value(model_catalog.get(alias), "escalate")
    return value in EFFORTS and value != "none"


def escalation_model(
    model: str,
    plan_lane: tuple[str, ...],
    pool: list[str],
    cooling: frozenset[str] = frozenset(),
) -> str:
    """The model a hard or STEM regenerate runs on (MODEL-02, owner, 2026-11-13; an everyday
    one runs quick since the owner's 2026-12-14 call, ``decision.regenerate_pace``): ``model``
    when it thinks at the escalate level (the maths lane on a paid plan), else the plan's model
    that does. A regenerate asks one level more (``thinking_level``), and the cheap everyday
    model sends no reasoning at any level, so "try again" on it repeated the same call
    (2026-11-13).

    The plan's thinking model is the first of its maths lane and that lane's backup
    (billing's ``math_lane_for``) that thinks: DeepSeek on a plan that has it, Claude
    Haiku 5.5 behind Qwen4 on Free. With neither usable (switched off, or its breaker
    open and cooling: ``cooling``), the cheapest of the pool that thinks; with none,
    ``model``."""
    if model not in model_catalog.known_ids() or thinks_on_escalate(model):
        return model
    usable = [alias for alias in pool if alias not in cooling]
    thinking = [alias for alias in usable if thinks_on_escalate(alias)]
    chosen = next((alias for alias in plan_lane if alias in thinking), None)
    if chosen is None and thinking:
        chosen = min(
            thinking, key=lambda alias: model_catalog.price_sort_key(model_catalog.get(alias))
        )
    return chosen or model
