"""Whether a fact's own sentence lasts, and whether it is sexual.

"User stated they want to bust a nut", from a chat of insults and dares, was saved as a
normal fact and thrown back at the user in a new chat (2026-12-06). Memory keeps what is
still worth knowing next week; a mood, a want of the moment or a line said to provoke is
not, and anything sexual is a sensitive topic.

The read sees only the fact's sentence, never the line it came from: asked inside the
extraction, beside the user's swear or joke, the memory model called "User is 19 years old"
and "User drives a 2015 Honda Civic" passing; read alone, none of 107 true facts was
(2026-12-06). Two reads; a fact counts as passing, or as sexual, only when both say so, so a
read that disagrees, or none at all, leaves it as it is.

Every fact a pass would write is read (``screen_writes``): a passing one is not saved, and a
sexual one is held to the sensitive-topics rule like any private fact. The recheck reads
saved facts the same way (``recheck``): a sexual one is labelled private, so that with
Include sensitive topics off, every account's default, it is not used
(``facts.without_unasked_private``); only ``--strict`` mutes a passing one. What the user
asked to keep is never read.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import partial

from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings
from app.gateways import litellm_gateway, mock_llm
from app.models.routing_lanes import ROUTING
from app.modules.memory.ops import EXPLICIT_IMPORTANCE
from app.modules.memory.sentence_reads import (
    by_number,
    every_read,
    numbered_messages,
    plain_yes,
    read_twice,
)
from app.modules.memory.writes_repository import MemoryFactWrite

logger = logging.getLogger(__name__)

_LASTING = "lasting"
_PASSING = "passing"
_TEXT_OPS = frozenset({"add", "update", "supersede"})
# The label a sexual fact is given: the extraction's for "anything sexual" (``llm``).
SEXUAL_SENSITIVITY = "highly_sensitive"


LASTING_MEANS = (
    "anything that is still worth knowing next week: who they are (name, age, school year, "
    "job, family, home), what they own, do or use, their habits, health, likes, dislikes, "
    "plans and goals, work or study that runs for days (homework, an essay, a course, a "
    "project, a job search), something they are dealing with (a leak, a move), something "
    "that happened to them, an event coming up (finals soon, a wedding in June), and how they "
    "want replies"
)
PASSING_MEANS = (
    "only these: how they feel or what their body is doing at this moment (bored, hungry, "
    "tired today, drunk, aroused), what they are doing this minute and will be done with "
    "within the hour (a nap, cooking eggs), what they want at this moment, or a claim made to "
    "joke, insult, dare, brag or provoke that they do not mean"
)


class _Kind(BaseModel):
    # Its line's number; a model's copy of the line's text is numbered by ``by_number``.
    fact: int | str
    # "lasting" or "passing"; anything else is None, which keeps the fact.
    lasting: str | None = None
    sexual: bool = False

    @field_validator("lasting", mode="before")
    @classmethod
    def _label(cls, raw: object) -> str | None:
        word = raw.strip().casefold() if isinstance(raw, str) else ""
        return word if word in {_LASTING, _PASSING} else None

    @field_validator("sexual", mode="before")
    @classmethod
    def _yes(cls, raw: object) -> bool:
        # Only a plain yes counts: "maybe", or nothing, leaves the fact as it is.
        return plain_yes(raw)


class _Kinds(BaseModel):
    facts: list[_Kind] = Field(default_factory=list)


_RULES = (
    "Each line is a fact saved about the user. For each one say:\n"
    f"- lasting: lasting when {LASTING_MEANS}: 'User wants to get fit this year', 'User "
    f"can't stand olives'. passing when {PASSING_MEANS}: 'User is sleepy', 'User wants "
    "tacos tonight', 'User is making scrambled eggs', 'User said the assistant sucks'. Work "
    "or study said as now is still lasting: 'User is currently working on chemistry "
    "homework'. A fact with any lasting part is lasting: 'User works at a bakery and is on a "
    "break now' is lasting. Read each line on "
    "its own: lines may repeat or contradict each other. When unsure, lasting.\n"
    "- sexual: yes when the fact is about the user's sex life, sexual wants, arousal, acts, "
    "habits or tastes, however it is worded; else no. Building a dating app, or a partner's "
    "name, is not sexual. When unsure, no.\n"
    'Return ONLY JSON (no markdown): {"facts": [{"fact": 1, "lasting": "lasting|passing", '
    '"sexual": "yes|no"}]} .'
)


@dataclass(frozen=True)
class FactKind:
    """What every read said of one fact: passing, and sexual, only when all of them did."""

    passing: bool = False
    sexual: bool = False


def in_every_read(count: int, reads: Sequence[_Kinds | None]) -> list[FactKind]:
    """For each of ``count`` facts, what every read agrees on (``sentence_reads``)."""
    present = every_read(reads)
    if present is None:
        return [FactKind()] * count
    labels = [{kind.fact: kind for kind in read.facts} for read in present]
    kinds: list[FactKind] = []
    for index in range(1, count + 1):
        said = [label.get(index) for label in labels]
        kinds.append(
            FactKind(
                passing=all(kind is not None and kind.lasting == _PASSING for kind in said),
                sexual=all(kind is not None and kind.sexual for kind in said),
            )
        )
    return kinds


async def _read(settings: Settings, texts: Sequence[str]) -> _Kinds | None:
    """One read; None when it fails, which leaves every fact as it is: a pass never loses
    its facts to this read's outage."""
    try:
        return await _ask(settings, texts)
    except Exception:
        logger.warning("Fact kind read failed; facts left as they are", exc_info=True)
        return None


async def _ask(settings: Settings, texts: Sequence[str]) -> _Kinds | None:
    return by_number(await _complete(settings, texts), texts)


async def _complete(settings: Settings, texts: Sequence[str]) -> _Kinds | None:
    return await litellm_gateway.complete_structured(
        settings=settings,
        model_alias=ROUTING.background,
        messages=numbered_messages(_RULES, texts),
        schema=_Kinds,
        max_tokens=2048,
        fallback_on_invalid=True,
    )


async def read_kinds(settings: Settings, texts: Sequence[str]) -> list[FactKind]:
    """For each fact, whether every read calls it passing, and whether every read calls it
    sexual."""
    return await read_twice(texts, partial(_read, settings), in_every_read)


async def screen_writes(
    settings: Settings,
    writes: list[MemoryFactWrite],
    *,
    include_sensitive: bool,
) -> tuple[list[MemoryFactWrite], int]:
    """A pass's writes without the facts every read calls passing, and with each fact every
    read calls sexual labelled private: then dropped unless the account includes sensitive
    topics. A fact the user asked to keep ("remember …": ``EXPLICIT_IMPORTANCE``) is not
    read. Returns the writes and how many were dropped."""
    screened = [
        index
        for index, write in enumerate(writes)
        if write.op in _TEXT_OPS and write.text and write.importance < EXPLICIT_IMPORTANCE
    ]
    if not screened or mock_llm.should_mock_llm(settings):
        return writes, 0
    kinds = dict(
        zip(screened, await read_kinds(settings, [writes[i].text for i in screened]), strict=True)
    )
    kept: list[MemoryFactWrite] = []
    for index, write in enumerate(writes):
        kind = kinds.get(index, FactKind())
        if kind.passing:
            logger.info("Skipping memory fact every read calls passing op=%s", write.op)
            continue
        if kind.sexual and write.sensitivity == "normal":
            if not include_sensitive:
                logger.info("Skipping sexual memory fact op=%s", write.op)
                continue
            write = replace(write, sensitivity=SEXUAL_SENSITIVITY)
        kept.append(write)
    return kept, len(writes) - len(kept)
