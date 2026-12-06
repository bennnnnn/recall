"""The reads a pass asks around ``compose_writes``, which itself does no IO (``yes_reads``).

Before it: a delete its line has nothing to do with goes, a finance fact that is a plan is
labelled normal, and a private fact the account would drop is kept when its line asks to
keep it in any language. After it: a new fact that restates what the user asked to forget,
from a passing mention, is not written, and a line the model deleted on is kept as a
forget when it asks for one.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass

from app.core.config import Settings
from app.modules.memory.facts import should_skip_sensitive_persist
from app.modules.memory.grounding import SourceLine, quoted_line
from app.modules.memory.ops import EXPLICIT_IMPORTANCE, normalize_memory_text
from app.modules.memory.pass_writes import forget_lines
from app.modules.memory.schemas import MemoryFactOp
from app.modules.memory.writes_repository import MemoryFactWrite
from app.modules.memory.yes_reads import (
    ASKS_TO_FORGET,
    ASKS_TO_KEEP,
    PLANS_NOT_MONEY,
    STRAY_DELETE,
    both_name_line,
    both_say_yes,
    restates_forgotten_rules,
    retires_forget_rules,
)

_TEXT_OPS = frozenset({"add", "update", "supersede"})


async def settled_ops(
    settings: Settings,
    ops: list[MemoryFactOp],
    *,
    sources: Sequence[SourceLine],
    include_sensitive: bool,
    explicit_remember: bool,
) -> list[MemoryFactOp]:
    """The model's ops without a delete its line has nothing to do with, a plan's finance
    label settled, and each private op the account would drop marked asked-to-keep when
    its line asks to keep it."""
    ops = await _without_stray_deletes(settings, ops, sources)
    money = [
        index
        for index, op in enumerate(ops)
        if op.op in _TEXT_OPS and op.sensitivity == "finance" and op.text
    ]
    plans = await both_say_yes(settings, PLANS_NOT_MONEY, [ops[i].text for i in money])
    for index, plan in zip(money, plans, strict=True):
        if plan:
            ops[index] = ops[index].model_copy(update={"sensitivity": "normal"})
    if include_sensitive or explicit_remember:
        return ops
    dropped = {
        index: line
        for index, op in enumerate(ops)
        if op.op in _TEXT_OPS
        and should_skip_sensitive_persist(
            sensitivity=op.sensitivity,
            text=normalize_memory_text(op.text),
            explicit_remember=False,
            include_sensitive=False,
        )
        and (line := quoted_line(op.quote, sources)) is not None
    }
    lines = list(dict.fromkeys(line.text for line in dropped.values()))
    asking = {
        line
        for line, asks in zip(lines, await both_say_yes(settings, ASKS_TO_KEEP, lines), strict=True)
        if asks
    }
    for index, line in dropped.items():
        if line.text in asking:
            ops[index] = ops[index].model_copy(update={"remember": True})
    return ops


async def _without_stray_deletes(
    settings: Settings, ops: list[MemoryFactOp], sources: Sequence[SourceLine]
) -> list[MemoryFactOp]:
    """The ops without a delete both reads say its quoted line has nothing to do with."""
    read: list[int] = []
    items: list[str] = []
    for index, op in enumerate(ops):
        # A delete names its fact by match_text, or by text as the writer reads it.
        named = op.match_text or op.text
        line = quoted_line(op.quote, sources) if op.op == "delete" and named else None
        if line is not None:
            read.append(index)
            items.append(f"fact: {named} | message: {' '.join(line.text.split())}")
    stray = await both_say_yes(settings, STRAY_DELETE, items)
    gone = {index for index, yes in zip(read, stray, strict=True) if yes}
    return [op for index, op in enumerate(ops) if index not in gone]


def _source_text(write: MemoryFactWrite, sources: Sequence[SourceLine]) -> str:
    """The user's line a write was read from, its spaces folded (its quote without one)."""
    line = quoted_line(write.source_quote, sources)
    said = line.text if line is not None else write.source_quote or ""
    return " ".join(said.split())


def _item(write: MemoryFactWrite, sources: Sequence[SourceLine]) -> str:
    """A write and the user's line it was read from, on one line, for a read."""
    return f"fact: {write.text} | message: {_source_text(write, sources)}"


async def without_restated(
    settings: Settings,
    writes: list[MemoryFactWrite],
    *,
    forgotten: Sequence[str],
    sources: Sequence[SourceLine],
) -> tuple[list[MemoryFactWrite], int]:
    """The writes without a new fact both reads call a passing restatement of something the
    user asked to forget. What the user asked to keep ("remember …") is news and stays."""
    if not forgotten:
        return writes, 0
    read = [
        index
        for index, write in enumerate(writes)
        if write.op in _TEXT_OPS and write.text and write.importance < EXPLICIT_IMPORTANCE
    ]
    items = [_item(writes[index], sources) for index in read]
    restated = await both_say_yes(settings, restates_forgotten_rules(forgotten), items)
    gone = {index for index, yes in zip(read, restated, strict=True) if yes}
    kept = [write for index, write in enumerate(writes) if index not in gone]
    return kept, len(gone)


async def asked_forgets(
    settings: Settings, ops: Sequence[MemoryFactOp], sources: Sequence[SourceLine]
) -> list[str]:
    """The lines the model's deletes quote that both reads call a forget or a
    stop-mentioning, in any language; news that changes a fact ("I sold my car") is none."""
    lines = forget_lines(ops, sources)
    asks = await both_say_yes(settings, ASKS_TO_FORGET, lines)
    return [line for line, asked in zip(lines, asks, strict=True) if asked]


async def retired_forgets(
    settings: Settings,
    writes: Sequence[MemoryFactWrite],
    *,
    forgotten: Sequence[str],
    sources: Sequence[SourceLine],
) -> list[str]:
    """The forget lines a kept write tells again as news, by both reads: their hold ends."""
    said = {" ".join(line.split()) for line in forgotten}
    # A fact read from a forget line itself ("does not want their job mentioned") is the
    # forget, never news about its subject.
    texts = [
        write
        for write in writes
        if write.op in _TEXT_OPS and write.text and _source_text(write, sources) not in said
    ]
    if not forgotten or not texts:
        return []
    items = [_item(write, sources) for write in texts]
    named = await both_name_line(settings, retires_forget_rules(forgotten), items)
    return list(dict.fromkeys(forgotten[n - 1] for n in named if 0 < n <= len(forgotten)))


@dataclass(frozen=True)
class ForgetChanges:
    """The forget lines a pass starts holding, and the ones it stops holding."""

    noted: list[str]
    retired: list[str]


async def forget_changes(
    settings: Settings,
    ops: Sequence[MemoryFactOp],
    writes: Sequence[MemoryFactWrite],
    *,
    forgotten: Sequence[str],
    sources: Sequence[SourceLine],
) -> ForgetChanges:
    """Both at once (``asked_forgets``, ``retired_forgets``)."""
    noted, retired = await asyncio.gather(
        asked_forgets(settings, ops, sources),
        retired_forgets(settings, writes, forgotten=forgotten, sources=sources),
    )
    return ForgetChanges(noted=noted, retired=retired)
