"""The reads a pass asks around ``compose_writes``, which itself does no IO (``yes_reads``).

Before it: drop unrelated deletes and chat-only preferences. A finance fact that is a plan is
labelled normal, and a private fact the account would drop is kept when its line asks to
keep it in any language. After it: a new fact that restates what the user asked to forget,
from a passing mention, is not written, and a line the model deleted on is kept as a
forget when it asks for one.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from app.core.aio import gather_or_cancel
from app.core.config import Settings
from app.modules.memory.commands import is_explicit_memory_command
from app.modules.memory.facts import should_skip_sensitive_persist
from app.modules.memory.grounding import SourceLine, quoted_line
from app.modules.memory.ops import normalize_memory_text
from app.modules.memory.pass_writes import forget_lines
from app.modules.memory.schemas import MemoryFactOp
from app.modules.memory.writes_repository import MemoryFactWrite
from app.modules.memory.yes_reads import (
    ASKS_TO_FORGET,
    ASKS_TO_KEEP,
    LOCAL_PREFERENCE,
    PLANS_NOT_MONEY,
    STRAY_DELETE,
    both_answer,
    both_name_lines,
    both_say_yes,
    forget_notes,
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
    """The model's ops checked against their source lines, a plan's finance
    label settled, and each private op the account would drop marked asked-to-keep when
    its line asks to keep it."""
    ops = await _check_source_scope(settings, ops, sources)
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


async def _check_source_scope(
    settings: Settings, ops: list[MemoryFactOp], sources: Sequence[SourceLine]
) -> list[MemoryFactOp]:
    """Drop a stray deletion or temporary preference only when both reads agree.

    A quote may be a fragment of a longer instruction. Compare with its own line,
    never a different line that happened to be processed in the same pass.
    """
    batches: dict[str, dict[int, str]] = {}
    for index, op in enumerate(ops):
        if op.op == "delete":
            rules, named = STRAY_DELETE, op.match_text or op.text
        elif op.op in _TEXT_OPS and (op.type == "preference" or op.topic == "preferences"):
            rules, named = LOCAL_PREFERENCE, op.text
        else:
            continue
        line = quoted_line(op.quote, sources) if named else None
        if line is not None:
            batches.setdefault(rules, {})[index] = (
                f"fact: {named} | message: {' '.join(line.text.split())}"
            )
    gone: set[int] = set()
    for rules, batch in batches.items():
        answers = await both_say_yes(settings, rules, list(batch.values()))
        gone.update(index for index, yes in zip(batch, answers, strict=True) if yes)
    return [op for index, op in enumerate(ops) if index not in gone]


def _source_text(write: MemoryFactWrite, sources: Sequence[SourceLine]) -> str:
    """The user's line a write was read from, its spaces folded (its quote without one)."""
    line = quoted_line(write.source_quote, sources)
    said = line.text if line is not None else write.source_quote or ""
    return " ".join(said.split())


def _item(write: MemoryFactWrite, sources: Sequence[SourceLine]) -> str:
    """A write and the user's line it was read from, on one line, for a read."""
    return f"fact: {write.text} | message: {_source_text(write, sources)}"


@dataclass(frozen=True)
class Restated:
    """The writes a pass keeps, how many went as a passing restatement of a forget, and
    the kept ones that tell something again as news (both reads said so, or their own
    line asks to keep it): only those may end a forget's hold (``retired_forgets``)."""

    kept: list[MemoryFactWrite]
    gone: int = 0
    news: list[MemoryFactWrite] = field(default_factory=list)


async def without_restated(
    settings: Settings,
    writes: list[MemoryFactWrite],
    *,
    forgotten: Sequence[str],
    sources: Sequence[SourceLine],
) -> Restated:
    """The writes without a new fact both reads call a passing restatement of something the
    user asked to forget. A fact whose own line asks to keep it ("remember …") is news and
    is not read: another line's "remember" in the same pass exempts nothing (review of
    #2876)."""
    if not forgotten:
        return Restated(kept=writes)
    asked = {
        index
        for index, write in enumerate(writes)
        if write.op in _TEXT_OPS
        and write.text
        and is_explicit_memory_command(_source_text(write, sources))
    }
    read = [
        index
        for index, write in enumerate(writes)
        if write.op in _TEXT_OPS and write.text and index not in asked
    ]
    items = [_item(writes[index], sources) for index in read]
    # The rules quote the user's forget lines: this call's own, so not marked for the cache.
    answers = await both_answer(
        settings, restates_forgotten_rules(forgotten), items, fixed_rules=False
    )
    gone = {index for index, answer in zip(read, answers, strict=True) if answer is True}
    news = asked | {index for index, answer in zip(read, answers, strict=True) if answer is False}
    return Restated(
        kept=[write for index, write in enumerate(writes) if index not in gone],
        gone=len(gone),
        news=[write for index, write in enumerate(writes) if index in news],
    )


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
    """The forget lines a write told again as news names, by both reads: their hold ends.
    ``writes`` are the news ``without_restated`` found, never a write a read was unsure of:
    a restatement one read missed must not end the hold (review of #2876)."""
    said = {" ".join(line.split()) for line in forgotten}
    # A pass that reads a forget line itself ("stop mentioning my job, and remember the
    # flat") ends no hold: its facts are read beside the forget, never news against it
    # (replays of #2876: a flat goal, or "the bot uses JavaScript", ended the job's hold).
    if any(" ".join(line.text.split()) in said for line in sources):
        return []
    texts = [write for write in writes if write.op in _TEXT_OPS and write.text]
    if not forgotten or not texts:
        return []
    # The fact alone: its message may mention the forgotten thing in passing ("finals in 2
    # weeks and i work every weekend"), and the fact, not the message, is the news.
    items = [write.text or "" for write in texts]
    notes = await forget_notes(settings, forgotten)
    if notes is None:
        return []
    # The rules hold the user's forget notes: this call's own, so not marked for the cache.
    named = await both_name_lines(settings, retires_forget_rules(notes), items, fixed_rules=False)
    return list(
        dict.fromkeys(
            forgotten[n - 1] for lines in named for n in sorted(lines) if 0 < n <= len(forgotten)
        )
    )


@dataclass(frozen=True)
class ForgetChanges:
    """The forget lines a pass starts holding, and the ones it stops holding."""

    noted: list[str]
    retired: list[str]


async def forget_changes(
    settings: Settings,
    ops: Sequence[MemoryFactOp],
    news: Sequence[MemoryFactWrite],
    *,
    forgotten: Sequence[str],
    sources: Sequence[SourceLine],
) -> ForgetChanges:
    """Both at once (``asked_forgets``, ``retired_forgets``). A pass that asks to forget
    ends no hold: the line it notes is not yet among ``forgotten``, and a fact read
    beside it ("deja de mencionar mi trabajo … y el piso") is no news against it."""
    noted, retired = await gather_or_cancel(
        asked_forgets(settings, ops, sources),
        retired_forgets(settings, news, forgotten=forgotten, sources=sources),
    )
    return ForgetChanges(noted=noted, retired=[] if noted else retired)
