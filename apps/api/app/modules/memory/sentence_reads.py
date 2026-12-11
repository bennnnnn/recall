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

from pydantic import BaseModel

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
    return " ".join(text.casefold().split()).rstrip(".")


def by_number[S: BaseModel](read: S | None, texts: Sequence[str]) -> S | None:
    """``read`` with each fact its model named by its text, not its number, given that line's
    number: the memory model wrote ``"fact": "User lives in Nairobi"`` for ``"fact": 1``, and
    31 of the reads in two runs of the extraction eval failed whole and fell back (Qwen4,
    2026-12-11). A line copied with its number ("1. User …") is that number. A fact naming
    no line makes the read none, as a failed read is: dropped alone, one fact would go
    unlabelled by this read while the others hold (review of #3013)."""
    if read is None:
        return None
    lines = {_line_key(text): index for index, text in enumerate(texts, start=1)}
    numbered = []
    for item in getattr(read, "facts", []):
        ref = item.fact
        if isinstance(ref, str):
            number = _named_line(ref, lines)
            if number is None:
                return None
            item = item.model_copy(update={"fact": number})
        numbered.append(item)
    return read.model_copy(update={"facts": numbered})


_NUMBERED_LINE = re.compile(r"^\s*(\d+)[.)]?(?:\s|$)")


def _named_line(ref: str, lines: dict[str, int]) -> int | None:
    """The line a fact given as text names: its number, written alone or before the line's
    words, or the line's own words."""
    numbered = _NUMBERED_LINE.match(ref)
    if numbered is not None:
        return int(numbered.group(1))
    return lines.get(_line_key(ref))
