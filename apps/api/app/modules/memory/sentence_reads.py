"""Reading saved facts by their own sentences, twice, and keeping only what both reads say.

The shape both sentence reads share (``world_facts``, ``lasting_facts``): the facts are
numbered, sent in batches with nothing of the chat they came from, read ``READS`` times at
once, and a label holds only when every read gives it. A read that fails, or a batch with
fewer reads, changes nothing; nor does one that raises.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable, Sequence

from pydantic import BaseModel, model_validator

from app.services.prompt_safety import wrap_untrusted

READS = 2
# Facts read in one call: a short label each fits the model's output room many times over.
BATCH = 40


def plain_yes(raw: object) -> bool:
    """A model's yes: ``true`` or the word yes; "maybe", or nothing, is a no."""
    return raw is True or (isinstance(raw, str) and raw.strip().casefold() in {"yes", "true"})


def numbered_messages(rules: str, texts: Sequence[str]) -> list[dict[str, str]]:
    """The rules, then the facts numbered from 1, wrapped as untrusted text."""
    numbered = "\n".join(f"{index}. {text}" for index, text in enumerate(texts, start=1))
    return [
        {"role": "system", "content": rules},
        {"role": "user", "content": wrap_untrusted("saved facts", numbered)},
    ]


def every_read[S: BaseModel](reads: Sequence[S | None]) -> list[S] | None:
    """All ``READS`` reads, or None when one is missing: then no label holds."""
    present = [read for read in reads if read is not None]
    return present if len(reads) >= READS and len(present) == len(reads) else None


async def read_twice[S: BaseModel, T](
    texts: Sequence[str],
    read: Callable[[Sequence[str]], Awaitable[S | None]],
    agree: Callable[[int, Sequence[S | None]], list[T]],
) -> list[T]:
    """For each text, what ``agree`` makes of its batch's reads, in order."""
    found: list[T] = []
    for start in range(0, len(texts), BATCH):
        batch = texts[start : start + BATCH]
        answers = await asyncio.gather(*(read(batch) for _ in range(READS)), return_exceptions=True)
        # A read that raised is no read: its batch keeps every fact as it is.
        reads = [None if isinstance(answer, BaseException) else answer for answer in answers]
        found.extend(agree(len(batch), reads))
    return found


def _line_key(text: str) -> str:
    return " ".join(text.casefold().split()).strip("\"'").rstrip(".")


def numbered_schema[S: BaseModel](schema: type[S], texts: Sequence[str]) -> type[S]:
    """``schema`` reading a fact named by its text as that line's number: the memory model
    wrote ``"fact": "User lives in Nairobi"`` for ``"fact": 1``, and 31 of the reads in two
    runs of the extraction eval failed whole and fell back (Qwen4, 2026-12-11). The line's
    words come first, then a number written before them ("1. User …") within the batch. A
    name matching no line stays text and fails ``fact: int``, so the backup model reads the
    batch, as it did before (review of #3013)."""
    lines = {_line_key(text): index for index, text in enumerate(texts, start=1)}

    def number(item: object) -> object:
        if not isinstance(item, dict) or not isinstance(item.get("fact"), str):
            return item
        named = _named_line(item["fact"], lines, len(texts))
        return item if named is None else {**item, "fact": named}

    class Numbered(schema):  # type: ignore[valid-type,misc]  # a class made per call, from a type parameter
        @model_validator(mode="before")
        @classmethod
        def _numbered(cls, raw: object) -> object:
            if isinstance(raw, dict) and isinstance(raw.get("facts"), list):
                return {**raw, "facts": [number(item) for item in raw["facts"]]}
            return raw

    Numbered.__name__ = schema.__name__
    return Numbered


# A number as the prompt writes one: alone ("2") or before the line's words with its mark
# ("2. User …"). "2 cats live with user", a reworded line, is no number (review of #3013).
_NUMBERED_LINE = re.compile(r"^\s*(\d+)(?:[.)](?:\s|$)|\s*$)")


def _named_line(ref: str, lines: dict[str, int], count: int) -> int | None:
    """The line a fact given as text names: the line's own words, else its number written
    alone or before them, when the batch has that line."""
    if (exact := lines.get(_line_key(ref))) is not None:
        return exact
    numbered = _NUMBERED_LINE.match(ref)
    if numbered is not None and 1 <= int(numbered.group(1)) <= count:
        return int(numbered.group(1))
    return None
