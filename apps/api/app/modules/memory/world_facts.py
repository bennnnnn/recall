"""Whether a saved fact's own sentence is about the user or about the world.

The gentle recheck's one question (``recheck``). It reads only the fact, never the chat it
came from: read against its line, "User speaks Amharic" (said asking what a word means) was
called about the world (2026-11-30). Two reads; a fact counts as about the world only when
both say so, so a read that disagrees, or none at all, keeps it.
"""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings
from app.gateways import litellm_gateway
from app.models.routing_lanes import ROUTING
from app.modules.memory.schemas import fact_about
from app.services.prompt_safety import wrap_untrusted

READS = 2
# Facts read in one call: a label each fits the model's output room many times over.
_BATCH = 40
_WORLD = "world"


class _About(BaseModel):
    fact: int
    # "user" or "world"; anything else is None, which keeps the fact.
    about: str | None = None

    @field_validator("about", mode="before")
    @classmethod
    def _label(cls, raw: object) -> str | None:
        return fact_about(raw)


class _Abouts(BaseModel):
    facts: list[_About] = Field(default_factory=list)


_RULES = (
    "Each line is a fact saved about the user. Say what each fact's sentence is about.\n"
    "- user: the user or something of theirs: their life, body, likes and views, how they "
    "want replies, languages, plans, work, history, things they own, their family and "
    "pets, the place they live or grew up. 'User speaks Amharic', 'User's car rattles' and "
    "'User aims to start a fishing company on Lake Tana' are about the user.\n"
    "- world: a place, thing, animal, people or truth in general, with no part of the user "
    "in it: 'Lake Tana becomes muddy in winter', 'Paris is expensive'.\n"
    "When unsure, it is about the user.\n"
    'Return ONLY JSON (no markdown): {"facts": [{"fact": 1, "about": "user|world"}]} .'
)


def _messages(texts: Sequence[str]) -> list[dict[str, str]]:
    numbered = "\n".join(f"{index}. {text}" for index, text in enumerate(texts, start=1))
    return [
        {"role": "system", "content": _RULES},
        {"role": "user", "content": wrap_untrusted("saved facts", numbered)},
    ]


def in_every_read(count: int, reads: Sequence[_Abouts | None]) -> list[bool]:
    """For each of ``count`` facts, whether all ``READS`` reads call it about the world."""
    if len(reads) < READS or any(read is None for read in reads):
        return [False] * count
    labels = [{about.fact: about.about for about in read.facts} for read in reads if read]
    return [all(label.get(index) == _WORLD for label in labels) for index in range(1, count + 1)]


async def _read(settings: Settings, texts: Sequence[str]) -> _Abouts | None:
    return await litellm_gateway.complete_structured(
        settings=settings,
        model_alias=ROUTING.background,
        messages=_messages(texts),
        schema=_Abouts,
        max_tokens=1024,
        fallback_on_invalid=True,
    )


async def about_the_world(settings: Settings, texts: Sequence[str]) -> list[bool]:
    """For each fact, True only when every read calls it about the world."""
    found: list[bool] = []
    for start in range(0, len(texts), _BATCH):
        batch = texts[start : start + _BATCH]
        reads = [await _read(settings, batch) for _ in range(READS)]
        found.extend(in_every_read(len(batch), reads))
    return found
