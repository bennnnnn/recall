"""A "Try again" at the pace its question needs: an everyday one quick, a hard or STEM one
thinking.

MODEL-02 (owner, 2026-11-13) moved every regenerate on Auto to the plan's thinking model at its
escalate level (``model_routing.thinking.escalation_model``): the everyday model sends no
reasoning, so "try again" on it repeated the same call. On an everyday question that cost the
first word: a history question's regenerate waited 24.8 s on DeepSeek at high (QA chat,
2026-12-13). The owner narrowed it (2026-12-14): only a hard or a maths, physics or chemistry
question escalates; an everyday one runs on Claude Haiku 5.5 with thinking off
(``ROUTING.regenerate_everyday``), another model than the one that answered, so the answer
still changes.

The turn loads with the escalation, as before, and with the quick model when one is usable
(``choice.resolve_regenerate_quick``: none on a model the user picked, with Auto off, with
Claude Haiku 5.5 switched off or its breaker cooling, or for a line with a photo, whose model
is the one that reads it). The read then picks, by the subject and effort the rest of the turn
routes by (``decided_turn._routed_by``):

- hard (effort "high") or a maths, physics or chemistry subject: the escalation stands;
- a line the subject readers claimed as maths, physics or chemistry (a solve, verified or
  not, or a worked layout), whatever the read calls it: the escalation stands too, so numbers
  a server path worked keep their lane and level as on any turn (``decided_turn``), and the
  same line paces alike with the read in time or late (review of #3063: "What's 15% of $240?"
  read as everyday ran quick, and escalated with the read late);
- anything else: the quick model, thinking off, the escalation's model its first backup.

With no read in time only the readers' claims decide: any other line is quick. The read is in
within its wait on nearly every turn; the word rules for "hard" are a rough fallback
(``model_routing.thinking``) that would send the slow path back on long everyday questions,
while the readers' own claims on a maths, physics or chemistry line are what MODEL-02 was
decided on.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.modules.chat.decision.decider_read import READ_SUBJECTS
from app.modules.chat.turn_trace import note_route

if TYPE_CHECKING:
    from app.modules.chat.turn_prep.context import StreamContext


def pace_at_stake(ctx: StreamContext) -> bool:
    """A regenerate the read still picks the pace of: the turn waits for it."""
    return ctx.regenerate_quick is not None


def pace_the_regenerate(ctx: StreamContext, subject: str | None, effort: str | None) -> None:
    """The regenerate's model and thinking, by the read's ``subject`` and ``effort`` (None:
    no read in time). A turn with no quick model keeps its escalation."""
    quick = ctx.regenerate_quick
    if quick is None:
        return
    ctx.regenerate_quick = None
    if _thinks(ctx, subject, effort):
        return
    note_route("regenerate_quick")
    backups = dict.fromkeys([ctx.model, *ctx.fallback_models])
    ctx.fallback_models = [alias for alias in backups if alias != quick]
    ctx.model, ctx.thinking = quick, "off"


def _thinks(ctx: StreamContext, subject: str | None, effort: str | None) -> bool:
    """The question earns the escalation: a maths, physics or chemistry line by the subject
    readers, read or not, or hard or a school science by the read."""
    claimed = (
        ctx.verified_subject is not None
        or ctx.unverified_subject is not None
        or ctx.solver_unverified
        or ctx.worked is not None
    )
    return claimed or effort == "high" or subject in READ_SUBJECTS
