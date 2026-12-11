"""Whether a saved fact's own sentence is about the user or about the world.

The gentle recheck's first question (``recheck``); its second is ``lasting_facts``. It
reads only the fact, never the chat it came from: read against its line, "User speaks
Amharic" (said asking what a word means) was called about the world (2026-11-30). Two reads;
a fact counts as about the world only when both say so, so a read that disagrees, or none
at all, keeps it (``sentence_reads``).
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial

from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings
from app.gateways import litellm_gateway
from app.models.routing_lanes import ROUTING
from app.modules.memory.schemas import ABOUT_USER, ABOUT_WORLD, fact_about
from app.modules.memory.sentence_reads import (
    by_number,
    every_read,
    numbered_messages,
    read_twice,
)

_WORLD = "world"


class _About(BaseModel):
    # Its line's number; a model's copy of the line's text is numbered by ``by_number``.
    fact: int | str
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
    f"- user: {ABOUT_USER}. 'User speaks Amharic', 'User's car rattles' and "
    "'User aims to start a fishing company on Lake Tana' are about the user.\n"
    f"- world: {ABOUT_WORLD}: 'Lake Tana becomes muddy in winter', 'Paris is expensive'.\n"
    "When unsure, it is about the user.\n"
    'Return ONLY JSON (no markdown): {"facts": [{"fact": 1, "about": "user|world"}]} .'
)


def in_every_read(count: int, reads: Sequence[_Abouts | None]) -> list[bool]:
    """For each of ``count`` facts, whether every read calls it about the world."""
    present = every_read(reads)
    if present is None:
        return [False] * count
    labels = [{about.fact: about.about for about in read.facts} for read in present]
    return [all(label.get(index) == _WORLD for label in labels) for index in range(1, count + 1)]


async def _read(settings: Settings, texts: Sequence[str]) -> _Abouts | None:
    read = await litellm_gateway.complete_structured(
        settings=settings,
        model_alias=ROUTING.background,
        messages=numbered_messages(_RULES, texts),
        schema=_Abouts,
        max_tokens=1024,
        fallback_on_invalid=True,
    )
    return by_number(read, texts)


async def about_the_world(settings: Settings, texts: Sequence[str]) -> list[bool]:
    """For each fact, True only when every read calls it about the world."""
    return await read_twice(texts, partial(_read, settings), in_every_read)
