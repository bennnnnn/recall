"""Auto's lane and effort for a turn the read decided (``decided_turn``): which subject and
effort routing follows, the lane that moves the turn's model to, and a fast (spoken) turn's
lane when the read gave no answer. ``decided_turn`` asks whether the lane may move at all
(``_lane_may_move``) before it moves it here."""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.aio import settled_result
from app.core.config import Settings
from app.models import model_catalog
from app.modules.billing import plan as plan_service
from app.modules.billing.entitlements import has_strong_everyday_model
from app.modules.chat.decision.decider_read import READ_SUBJECTS, stem_effort
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.model_routing.choice import everyday_for_language
from app.modules.chat.model_routing.decided import Effort, decided_lane, lane_backups
from app.modules.chat.turn_trace import note_route
from app.modules.turn_reading.turn import current_turn_reading

if TYPE_CHECKING:
    from app.modules.chat.turn_prep.context import StreamContext

# Each registered subject's name as the read says it ("math" is the read's "maths").
_READ_NAMES: dict[str, str] = {name: said for said, name in READ_SUBJECTS.items()}


def routed_by(
    ctx: StreamContext, settings: Settings, read: TurnDecision
) -> tuple[str | None, Effort]:
    """The subject and effort Auto's lane and the thinking follow: the read's, unless it calls
    the message no school subject while one of its several requests is a maths, physics or
    chemistry problem the subject readers claimed (``TurnReading.solve_subject``). Asked
    about the whole of "A ball is thrown from a 45 m cliff … Also solve x³ - 6x² + 11x - 6 = 0
    …, and remind me tomorrow at 7 pm", the read answered everyday (0.63 against 0.37 for the
    three sciences together), and the everyday model slipped on the arithmetic (2026-11-23).
    That problem is weighed as the read weighs one: its hard odds at the sciences' line."""
    effort: Effort = read.effort or "none"
    if read.subject in _READ_NAMES.values() or read.subject == "money":
        return read.subject, effort
    subject = _READ_NAMES.get(_claimed_subject(ctx, settings) or "")
    if subject is None:
        return read.subject, effort
    return subject, effort if read.hard_odds is None else stem_effort(read.hard_odds)


def _claimed_subject(ctx: StreamContext, settings: Settings, *, whole: bool = False) -> str | None:
    """The maths, physics or chemistry problem the subject readers claimed in one of the
    message's several requests (``TurnReading.solve_subject``); with ``whole``, in the
    message itself too (``TurnReading.subject``), which is all a one-request message has."""
    content = ctx.user_message_content or ""
    kept = current_turn_reading()
    if kept is None or not kept.reads(content, chemistry_enabled=settings.chemistry_enabled):
        return None
    return kept.solve_subject or (kept.subject if whole else None)


def fast_by_the_rules(ctx: StreamContext, settings: Settings) -> bool:
    """A fast turn (``spoken_turn``) the read gave no answer for goes on the everyday lane
    with thinking off, unless the subject readers claimed a maths, physics or chemistry
    problem in it, or it escalates: those keep the rules' lane and thinking, as typed. A
    one-question "solve 2x + 5 = 17" is claimed by the message's own subject; reading only
    the several-request one sent it to the everyday lane unthinking (review of #3111)."""
    if not settings.spoken_turn or ctx.thinking == "escalate":
        return False
    return not _claimed_subject(ctx, settings, whole=True)


def move_the_lane(
    ctx: StreamContext, settings: Settings, subject: str, effort: Effort, *, note: str
) -> None:
    """Move the turn's model to Auto's lane for the subject and effort, its backups after it
    (``note``: the trace's name for what decided it)."""
    if ctx.user is None:
        return
    pool = plan_service.model_pool(ctx.user, settings)
    lane = decided_lane(
        subject,
        effort,
        pool,
        cooling=ctx.cooling_models,
        strong_everyday=has_strong_everyday_model(ctx.user, settings),
        math_lane=plan_service.math_lane_for(ctx.user, settings),
    )
    if lane is None:
        return
    # A school question or a hard one keeps its lane in any language: on Free both run under
    # the everyday lane's name.
    spoken = (
        lane
        if subject in READ_SUBJECTS or effort == "high"
        else everyday_for_language(lane, ctx.user_message_content or "", pool, ctx.cooling_models)
    )
    moved = ".language" if spoken != lane else ""
    if moved:
        # Moved for its language, the reply stays as quick as the everyday lane's.
        ctx.thinking = "off"
    lane = spoken
    note_route(f"{note}{moved}")
    # A lane's own backup first (Haiku), then the rules' model, then the pool's order.
    own = lane_backups(subject, lane, pool, ctx.cooling_models)
    backups = model_catalog.backups_after(lane, [*own, ctx.model, *ctx.fallback_models])
    ctx.model, ctx.fallback_models = lane, backups


def stem_reply(ctx: StreamContext, settings: Settings) -> bool:
    """A maths, physics or chemistry reply, which a model that allows it sends from its
    cheapest full-precision host (owner, 2026-12-19: "stem slow and chat fast";
    ``provider_call.STEM_HOSTS``): one a subject solver answered or declined, the read
    routed as one (or, on a turn that did not wait for it, the read settled as one by the
    time the reply starts), or the subject readers claimed when the read gave no answer.
    Never a spoken turn: live talk waits on its first sentence in silence, and stays on the
    fastest hosts ("chat fast"). Never a held worked reply either (``ctx.worked``: a
    calculation nothing verified, kept from the phone until finalize settles it): the user
    sees nothing until its last word, 8-12 s on the cheap hosts against 1-3 s on the fastest
    (owner, 2026-12-20)."""
    if settings.spoken_turn or ctx.worked is not None:
        return False
    if ctx.verified_subject is not None or ctx.unverified_subject is not None:
        return True
    subject = ctx.routed_subject
    if subject is None and (read := settled_result(ctx.live_read)) is not None:
        subject = routed_by(ctx, settings, read)[0] if read.effort is not None else None
    if subject is not None:
        return subject in READ_SUBJECTS
    return _claimed_subject(ctx, settings, whole=True) is not None
