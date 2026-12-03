"""Does the message ask what Recall knows about the user? The Decider reads it, not a phrase.

"What do you know about me so far" read the whole store; "hiii. what do u know about me so
far", "what else do you have saved about me? list it", "what do you remember about me right
now" and "what else. like school, my job, my family" each missed the phrase rule and read
only the few facts nearest their words, often none: the reply said it knew "only your name
and plan" over 22 saved facts, then guessed an age from a birthday (live chat, 2026-12-03).

Asked in a call of its own, begun with the turn's read (``turn_decision``) for a user whose
memory is on; the prompt's memory read waits for it only when the store is too large to
read whole (``prompt.prompt_context``), and only as long as the reply waits for the read.
A yes reads every saved fact (the "self" scope). Measured on ``self_need_corpus.json``
(``tests/behavior/memory_read_eval.py``). Nothing here raises into a turn.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from app.core.config import Settings
from app.core.readings import keep_for_turn, kept_for_turn
from app.models.routing_lanes import ROUTING

logger = logging.getLogger(__name__)

# What the turn keeps the call as (``core.readings.keep_for_turn``).
SELF_READ = "self_read"
# The yes threshold, picked on the tuning half of the corpus.
SELF_AT = 0.5

SELF_QUESTION: Mapping[str, dict[str, Any]] = MappingProxyType(
    {
        "about_me": {
            "type": "noul",
            "instructions": (
                "Does the user's last message ask what the assistant knows, remembers or has "
                "saved about the user: who they are, everything it knows, a list of it, more "
                "of it (what else?), one part of their own life it should know (my family, "
                "my school, my job, my birthday), or push back that it knows more than it "
                "said? Not a question about anything else (a topic, a place, a person who is "
                "not them, the assistant itself), their to-do list or reminders, a request to "
                "remember or forget something, or what was said, written or decided in a "
                "conversation (a draft, a paragraph, a plan)."
            ),
        }
    }
)


def start_self_read(
    settings: Settings, text: str, *, earlier: list[tuple[str, str]], memory_on: bool
) -> asyncio.Task[float | None] | None:
    """The Decider's odds that ``text`` asks what Recall knows about the user, started now
    beside the turn's read and kept for the turn; None (nothing kept) when the read is off,
    memory is off or the line is empty. ``earlier``: the turns the read quotes
    (``turn_decision.earlier_turns``)."""
    if not (settings.live_read_enabled and memory_on and text.strip()):
        return None
    task = asyncio.create_task(_odds(settings, text, earlier))
    keep_for_turn(SELF_READ, task)
    return task


async def asks_about_self(settings: Settings) -> bool:
    """Whether this turn's line asks what Recall knows about the user: the self read, waited
    for as long as the reply waits for the turn's read. No read, a late one or a failed
    one: no, and the word rules' scope stands."""
    task = kept_for_turn(SELF_READ)
    if not isinstance(task, asyncio.Task):
        return False
    done, _ = await asyncio.wait([task], timeout=settings.live_read_wait_seconds)
    if not done or task.cancelled() or task.exception() is not None:
        return False
    odds = task.result()
    return odds is not None and odds >= SELF_AT


async def _odds(settings: Settings, text: str, earlier: list[tuple[str, str]]) -> float | None:
    from app.core.redis import get_redis_client
    from app.gateways.decider_gateway import decide
    from app.gateways.llm_spend import meter_reported_cost
    from app.models import model_catalog
    from app.modules.chat.decision.turn_decision import decision_messages
    from app.services import model_health
    from app.services import quota as quota_service

    alias = ROUTING.decider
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
            questions=dict(SELF_QUESTION),
            seconds=settings.live_read_timeout_seconds,
        )
    except Exception as exc:  # A read is a hint: the word rules' scope stands.
        logger.info("self read failed (%s)", type(exc).__name__)
        return None
    meter_reported_cost(alias, reply.usage.cost)
    answer = reply.answers.get("about_me")
    return None if answer is None or answer.noul is None else float(answer.noul)
