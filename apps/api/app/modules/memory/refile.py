"""File the facts an old area page held under the fixed topics.

Areas, a page the model named per subject ("Lake Tana", "Lunch", "My car"), are gone
(owner, 2026-11-28): a fact is filed under one of the fixed topics (``topics``). Facts
saved under an area (``area:<slug>``) read as Other until this files them: one cheap model
read per batch of a user's area facts picks a fixed topic for each, and the server takes
only a topic on the list (``topics.parse_topic``), else Other. The fact's type follows its
topic, as every write's does. ``recheck`` runs it beside its own pass; no fact is muted or
deleted here.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select, update

from app.core.config import Settings
from app.core.db import SessionLocal
from app.gateways import litellm_gateway
from app.models.orm import Memory, MemoryArea
from app.models.routing_lanes import ROUTING
from app.modules.memory.cache import invalidate_memory_block
from app.modules.memory.llm import documents_guide
from app.modules.memory.topics import (
    FALLBACK_TOPIC,
    LEGACY_AREA_PREFIX,
    parse_topic,
    topic_memory_type,
)
from app.services.prompt_safety import wrap_untrusted

logger = logging.getLogger(__name__)

# Facts read in one call: a topic each fits the model's output room many times over.
_BATCH = 40


@dataclass(frozen=True)
class AreaFact:
    id: UUID
    text: str
    area: str


@dataclass(frozen=True)
class Refiling:
    fact: AreaFact
    topic: str


class _Filing(BaseModel):
    fact: int
    # A fixed topic, or None for anything else (an area included): then Other.
    topic: str | None = None

    @field_validator("topic", mode="before")
    @classmethod
    def _fixed(cls, raw: object) -> str | None:
        return parse_topic(raw) if isinstance(raw, str) else None


class _Filings(BaseModel):
    facts: list[_Filing] = Field(default_factory=list)


_SHAPE = '{"facts": [{"fact": 1, "topic": "one of the topics above"}]}'


def _messages(facts: Sequence[AreaFact]) -> list[dict[str, str]]:
    numbered = "\n".join(f"{index}. {fact.text}" for index, fact in enumerate(facts, start=1))
    return [
        {
            "role": "system",
            "content": (
                "These facts about the user were filed under pages that no longer exist. "
                "File each under the one topic it belongs to. Return ONLY JSON (no "
                f"markdown): {_SHAPE} .\n{documents_guide()}\n"
                "- One entry per fact, numbered as given; notes when none fits better."
            ),
        },
        {"role": "user", "content": wrap_untrusted("saved facts", numbered)},
    ]


def chosen_topics(facts: Sequence[AreaFact], filings: _Filings | None) -> list[Refiling]:
    """Each fact the model answered for, with the topic it chose (Other when none it named
    fits). A fact it left out keeps its area for a later run: nothing is filed unread."""
    by_number = {filing.fact: filing.topic for filing in (filings.facts if filings else [])}
    return [
        Refiling(fact, by_number[index] or FALLBACK_TOPIC)
        for index, fact in enumerate(facts, start=1)
        if index in by_number
    ]


async def area_facts(user_id: UUID) -> list[AreaFact]:
    async with SessionLocal() as session:
        result = await session.execute(
            select(Memory.id, Memory.text, Memory.topic)
            .where(Memory.user_id == user_id, Memory.topic.startswith(LEGACY_AREA_PREFIX))
            .order_by(Memory.created_at)
        )
        return [AreaFact(*row) for row in result.all()]


async def refilings(settings: Settings, user_id: UUID) -> list[Refiling]:
    """Every area fact of the user, any status, with the fixed topic it moves to."""
    facts = await area_facts(user_id)
    chosen: list[Refiling] = []
    for start in range(0, len(facts), _BATCH):
        batch = facts[start : start + _BATCH]
        filings = await litellm_gateway.complete_structured(
            settings=settings,
            model_alias=ROUTING.background,
            messages=_messages(batch),
            schema=_Filings,
            max_tokens=1024,
            fallback_on_invalid=True,
        )
        if filings is None:
            # No answer (the provider failed, its JSON did not hold, or mock chat): the batch
            # keeps its area topics for a later run, never all filed under Other unread.
            logger.warning("Refile read gave no answer user_id=%s facts=%s", user_id, len(batch))
            continue
        chosen.extend(chosen_topics(batch, filings))
    return chosen


async def apply_refilings(user_id: UUID, chosen: Sequence[Refiling]) -> None:
    """Move each fact to its topic, its type with it. One transaction."""
    if not chosen:
        return
    async with SessionLocal() as session:
        try:
            for refiling in chosen:
                await session.execute(
                    update(Memory)
                    .where(Memory.id == refiling.fact.id, Memory.user_id == user_id)
                    .values(topic=refiling.topic, type=topic_memory_type(refiling.topic))
                )
            left = await session.scalar(
                select(Memory.id)
                .where(Memory.user_id == user_id, Memory.topic.startswith(LEGACY_AREA_PREFIX))
                .limit(1)
            )
            if left is None:
                # No fact is filed under an area now: the old pages' titles and summaries go.
                await session.execute(delete(MemoryArea).where(MemoryArea.user_id == user_id))
            await session.commit()
        except Exception:
            await session.rollback()
            raise
    await invalidate_memory_block(user_id)
