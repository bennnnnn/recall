"""Does the line ask Recall to forget something about the user? The Decider reads it.

The forget rule reads "forget that/this/my/about …" at the start of a clause. "ok. also
forget the thing about my niece doing physics, not important", "and forget the wifi thing
thats fixed" and "i told you to forget the wifi thing already, its fixed. why is it back"
missed it: nothing was deleted, and the reply said it could not edit memory from chat and
sent the user to Settings (live chat, 2026-12-03, daniel#78, #129, #131).

A line that names a removal at all (``memory.commands.names_a_removal``: "forget",
"delete", "erase", "get rid of" …) and that the rule did not read as a forget gets
this question (forget it, stop bringing it up, or neither), in a call of its own begun beside
the turn's read; the memory command, done before the reply
(``prompt.prompt_memory.apply_memory_command``), waits for it, and on "forget" or "mute" the
line is a forget: "please don't keep bringing up my ex" deletes the fact as "forget my ex"
does, since a stop-mentioning is a forget (owner, 2026-12-05), and the post-turn pass, told
the same, deletes it too. The question still asks the two apart, as it was measured; the
odds of either are the yes. Any other line asks nothing and waits for nothing. Measured
on ``forget_need_corpus.json`` (``tests/behavior/memory_read_eval.py forget``).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from app.core.config import Settings
from app.modules import memory as memory_service
from app.modules.chat.decision.memory_odds import kept_yes, start_odds
from app.services.subject_scan import without_photo_reading

# What the turn keeps the call as (``core.readings.keep_for_turn``).
FORGET_READ = "forget_read"
# The yes threshold, picked on the tuning half of the corpus.
FORGET_AT = 0.5

FORGET_QUESTION: Mapping[str, dict[str, Any]] = MappingProxyType(
    {
        "memory": {
            "type": "choice",
            "instructions": (
                "What does the user's last message ask the assistant to do with something it "
                "knows or was told about the user or their life (a fact, something they said "
                "before), in any words?"
            ),
            "criteria": {
                "forget": "forget, delete or stop keeping it, a complaint that it still "
                "remembers one included",
                "mute": "keep it but stop bringing it up or mentioning it in replies",
                "none": "nothing of that: dropping the current question or topic (forget it, "
                "never mind), deleting or removing part of a text, list, file, account or "
                "to-do, how to delete or remove a thing, a request to remember, or saying "
                "they forgot something",
            },
        }
    }
)
# The choices that make the line a forget: a "mute" is one too (owner, 2026-12-05).
FORGET_CHOICES = ("forget", "mute")


def start_forget_read(
    settings: Settings, text: str, *, earlier: list[tuple[str, str]], memory_on: bool
) -> asyncio.Task[float | None] | None:
    """The Decider's odds that ``text`` asks to forget something about the user, started now
    and kept for the turn; None (nothing asked) when the read or memory is off, the line
    names no removal, or the rules already read it: a forget they apply, or "forget
    everything you know about me", which waits for the user's tap on its card."""
    # A scan's reading is the photo's text, never the user's ask (``without_photo_reading``,
    # as the memory command reads it).
    text = without_photo_reading(text)
    if not (settings.live_read_enabled and memory_on and memory_service.names_a_removal(text)):
        return None
    if memory_service.memory_command(text) == "forget":
        return None
    if memory_service.memory_reset_request(text) is not None:
        return None
    return start_odds(
        settings,
        text,
        earlier=earlier,
        questions=FORGET_QUESTION,
        kept_as=FORGET_READ,
        choice=FORGET_CHOICES,
    )


async def asks_to_forget(settings: Settings) -> bool:
    """Whether this turn's line asks to forget something about the user: the forget read,
    waited for as long as the reply waits for the turn's read. None started, late or
    failed: no, and the rules' reading stands."""
    return await kept_yes(settings, FORGET_READ, FORGET_AT)
