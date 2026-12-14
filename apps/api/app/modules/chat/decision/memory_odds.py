"""One yes-or-no Decider question about a chat line, asked beside the turn's read and kept
for the turn: what the memory reads (``self_read``, ``forget_read``) share.

Each is a call of its own, so its question is weighed alone (the Decider weighs one call's
questions together, and the turn's read is measured as it is). The prompt waits for one
only where its answer changes what the turn does, and never longer than the reply waits
for the turn's read. Nothing here raises into a turn: no answer is a no.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

from app.core.config import Settings
from app.core.readings import keep_for_turn, kept_for_turn
from app.models.routing_lanes import ROUTING

logger = logging.getLogger(__name__)


def start_odds(
    settings: Settings,
    text: str,
    *,
    earlier: list[tuple[str, str]],
    questions: Mapping[str, dict[str, Any]],
    kept_as: str,
    choice: tuple[str, ...] | None = None,
) -> asyncio.Task[float | None]:
    """The Decider's odds of yes to ``questions`` (one question) about ``text``, started now
    and kept for the turn as ``kept_as``: a noul's yes, or a choice question's ``choice``
    (the odds of any of them).
    ``earlier``: the turns the read quotes (``turn_decision.earlier_turns``)."""
    task = asyncio.create_task(decider_odds(settings, text, earlier, questions, choice))
    keep_for_turn(kept_as, task)
    return task


async def kept_yes(
    settings: Settings, kept_as: str, at: float, *, wait: float | None = None
) -> bool:
    """Whether the call kept as ``kept_as`` said yes (odds at or past ``at``), waited for as
    long as the reply waits for the turn's read, or ``wait`` seconds: what is left of a wait
    already begun. None started, late or failed: no."""
    task = kept_for_turn(kept_as)
    if not isinstance(task, asyncio.Task):
        return False
    timeout = settings.live_read_wait_seconds if wait is None else max(0.0, wait)
    done, _ = await asyncio.wait([task], timeout=timeout)
    if not done or task.cancelled() or task.exception() is not None:
        return False
    odds = task.result()
    return odds is not None and odds >= at


async def decider_odds(
    settings: Settings,
    text: str,
    earlier: list[tuple[str, str]],
    questions: Mapping[str, dict[str, Any]],
    choice: tuple[str, ...] | None = None,
) -> float | None:
    """The Decider's odds of yes to the one question in ``questions`` (a noul), or of any
    of its ``choice`` (a choice question); None past the day's spend cap, with its breaker open,
    on any failure, or with no answer to it."""
    from app.core.redis import get_redis_client
    from app.gateways.decider_gateway import decide
    from app.gateways.llm_spend import meter_reported_cost
    from app.models import model_catalog
    from app.modules.chat.decision.turn_decision import decision_messages
    from app.services import model_health
    from app.services import quota as quota_service

    alias = ROUTING.decider
    (name,) = questions
    try:
        redis = get_redis_client()
        # Past the day's spend cap nothing is read; a Decider whose breaker is open is not
        # waited on (the turn's read passes it over too).
        if await quota_service.global_spend_exceeded(redis, settings):
            return None
        if alias in (await model_health.read_breakers(redis, settings, [alias])).cooling:
            return None
        model = model_catalog.get(alias).model.removeprefix("openrouter/")
        reply = await decide(
            settings,
            model=model,
            state=decision_messages(text, earlier)[-1]["content"],
            questions=dict(questions),
            seconds=settings.live_read_timeout_seconds,
        )
    except Exception as exc:  # A read is a hint: the word rules stand.
        logger.info("memory read failed (%s)", type(exc).__name__)
        return None
    meter_reported_cost(alias, reply.usage.cost)
    answer = reply.answers.get(name)
    if answer is None:
        return None
    if choice is None:
        return None if answer.noul is None else float(answer.noul)
    odds = [answer.probabilities[name] for name in choice if name in answer.probabilities]
    return float(sum(odds)) if odds else None
