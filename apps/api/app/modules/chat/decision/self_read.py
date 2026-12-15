"""Does the message ask what Recall knows about the user? The Decider reads it, not a phrase.

"What do you know about me so far" read the whole store; "hiii. what do u know about me so
far", "what else do you have saved about me? list it", "what do you remember about me right
now" and "what else. like school, my job, my family" each missed the phrase rule and read
only the few facts nearest their words, often none: the reply said it knew "only your name
and plan" over 22 saved facts, then guessed an age from a birthday (live chat, 2026-12-03).

Asked in a call of its own, begun with the turn's read (``turn_decision``) for a user whose
memory is on; the prompt's memory read waits for it only when the store is too large to
read whole (``prompt.prompt_context``), and only as long as the reply waits for the read.
A yes reads every saved fact (the "self" scope). A store read whole takes the yes later, only
if it is in by then (``decision.self_answer``): nothing waits for it. Measured on ``self_need_corpus.json``
(``tests/behavior/memory_read_eval.py``). Nothing here raises into a turn.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from app.core.config import Settings
from app.modules.chat.decision.memory_odds import kept_yes, start_odds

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
    return start_odds(settings, text, earlier=earlier, questions=SELF_QUESTION, kept_as=SELF_READ)


async def asks_about_self(settings: Settings, *, wait: float | None = None) -> bool:
    """Whether this turn's line asks what Recall knows about the user: the self read, waited
    for as long as the reply waits for the turn's read, or ``wait``, what is left of that
    wait. No read, a late one or a failed one: no, and the word rules' scope stands."""
    return await kept_yes(settings, SELF_READ, SELF_AT, wait=wait)
