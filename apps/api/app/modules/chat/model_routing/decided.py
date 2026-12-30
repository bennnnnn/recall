"""Auto's lane and thinking level for a turn its read decided (``chat.decision.turn_decision``).

The word rules (``route``) chose Auto's lane from trigger words, a length, a code fence and
the subject readers; whatever they missed fell to the everyday lane. In a 100-chat check-up
on Pro (2026-11-10) 76 of 134 turns went to the everyday model, easy STEM questions the
readers missed thought for up to 28 s there, and a hard question almost never reached the
strong one. The read now says the subject and the effort; this maps them to a lane through
catalog data (``ROUTING.decided``) and to a level each model's catalog entry spells out
(``gateways.reasoning``), so routing names no model. The rules decide only with no read.
"""

from __future__ import annotations

from typing import Literal

from app.gateways.reasoning import ThinkingLevel
from app.models.routing_lanes import ROUTING
from app.modules.billing.plan import pick_math_lane, pick_preferred_tier
from app.modules.chat.decision.decider_read import READ_SUBJECTS

Effort = Literal["none", "low", "high"]
_EFFORTS: tuple[Effort, ...] = ("none", "low", "high")
# none thinks lightly; low takes the model's cheapest level that thinks; high its most.
_LEVELS: dict[Effort, ThinkingLevel] = {"none": "light", "low": "hard", "high": "deep"}
# Maths, physics and chemistry think only when the read calls them hard. It called 43% of
# easy textbook problems "low" (2026-11-10), and thinking on them took DeepSeek 11.7 s
# (C17, atoms in 2 mol of glucose) and 15.5 s (C14) to the first word, live 2026-11-10;
# with thinking off it kept the worked layout on all 17 unverified questions tried and
# was right on 97-100% at 0.4 s.
_STEM = frozenset(READ_SUBJECTS)


def decided_level(subject: str | None, effort: Effort) -> ThinkingLevel:
    """The thinking level the read's subject and effort ask for. A hard STEM problem
    (Kirchhoff's laws round two loops) thinks at the model's level that thinks, not its
    most: the answer is the solver's kind of work, laid out step by step. An easy textbook
    problem does not, however many parts it has (owner, 2026-12-03)."""
    if subject in _STEM:
        return "hard" if effort == "high" else "light"
    return _LEVELS[effort]


def fast_effort(subject: str | None, effort: Effort, *, fast: bool) -> Effort:
    """The effort a fast turn (``spoken_turn``: live talk) is routed by: none, so
    Auto's everyday lane and no thinking, unless the subject is maths, physics or chemistry,
    which keeps the read's effort and so the lane and thinking a typed turn would get."""
    return "none" if fast and subject not in _STEM else effort


def fast_level(subject: str | None, level: bool | str, *, fast: bool) -> bool | str:
    """The thinking of a fast turn: none for everyday talk, where it is only silence before the
    voice. Maths, physics and chemistry keep their light thinking (about half a second): with
    none, DeepSeek told a user who said "two plus three is five" in Amharic that it is four, and
    agreed that ten minus three is six (2026-12-29)."""
    return "off" if fast and level == "light" and subject not in _STEM else level


def decided_lane(
    subject: str,
    effort: Effort,
    pool: list[str],
    *,
    cooling: frozenset[str] = frozenset(),
    strong_everyday: bool = False,
    math_lane: tuple[str, str] | None = None,
) -> str | None:
    """Auto's model for the read's subject and effort, from the user's ``pool``; None keeps
    the word rules' lane (a subject the table leaves out, money). A model whose breaker is
    open and cooling (``cooling``) is passed over while another is left: the turn would
    wait out its timeout. A half-open one is not: the turn that claims its probe tries it.
    ``strong_everyday``: the plan's everyday lane is the stronger model (Pro,
    ``entitlements.has_strong_everyday_model``). ``math_lane``: the plan's maths
    lane and its backup (billing's ``math_lane_for``)."""
    lanes = ROUTING.decided.get(subject)
    if lanes is None or not pool:
        return None
    lane = lanes[_EFFORTS.index(effort)]
    usable = [alias for alias in pool if alias not in cooling] or pool
    if lane == "everyday" and strong_everyday and ROUTING.everyday_strong in usable:
        return ROUTING.everyday_strong
    if lane == "math":
        return pick_math_lane(math_lane, usable)
    preferred = {"everyday": ROUTING.everyday, "hard": ROUTING.hard}[lane]
    return pick_preferred_tier(preferred, usable)


def math_backups(
    subject: str, lane: str, pool: list[str], cooling: frozenset[str] = frozenset()
) -> list[str]:
    """The model a STEM turn falls back to first when its maths lane fails: Claude Haiku 5.5
    behind DeepSeek and behind Qwen4 (``ROUTING.math_backups``), when
    the pool has it and its breaker is closed. Other subjects keep the pool's order."""
    backup = ROUTING.math_backups.get(lane)
    if subject not in _STEM or backup is None or backup not in pool or backup in cooling:
        return []
    return [backup]


def everyday_backups(
    lane: str, pool: list[str], cooling: frozenset[str] = frozenset()
) -> list[str]:
    """The everyday lane's own first backup (``ROUTING.everyday_backup``, Claude Haiku 5.5),
    when the read put the turn on that lane, the pool has it and its breaker is closed: the
    rules' model behind it may be one the lane meant to avoid (review of #2998)."""
    backup = ROUTING.everyday_backup
    if lane != ROUTING.everyday or backup not in pool or backup in cooling:
        return []
    return [backup]


def lane_backups(
    subject: str, lane: str, pool: list[str], cooling: frozenset[str] = frozenset()
) -> list[str]:
    """A lane's own backups, first in its fallbacks: a STEM lane's (``math_backups``), the
    everyday lane's (``everyday_backups``)."""
    return math_backups(subject, lane, pool, cooling) + everyday_backups(lane, pool, cooling)
