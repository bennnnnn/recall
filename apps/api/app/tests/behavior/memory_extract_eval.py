"""Measure what memory extraction saves: real facts kept, made-up and passing ones not.

A script, not a test: it calls the real memory model through the gateway, so it needs an
OpenRouter key in the environment, and nothing else (no database, no writes).

    python -m app.tests.behavior.memory_extract_eval --runs 2
    python -m app.tests.behavior.memory_extract_eval --extra private_cases.json --show

Each case of ``memory_extract_corpus.json`` is one live pass: the unread user lines, the
chat before them and the saved facts. It runs the way ``extraction_workflow`` runs it (the
small-talk skip, the model call, the reads around ``compose_writes`` in ``pass_reads``, the
second read of each fact's sentence ``lasting_facts.screen_writes``) and reads the facts it would write.

- ``expect``: keyword sets; each must be matched by a saved fact (every word of the set
  appears in it, any case). Recall is the share matched.
- ``optional``: sets a saved fact may match without counting either way.
- Every other saved fact is a false one. Precision is right facts over saved facts.
- A saved fact that matches two ``expect`` sets is merged ("User is a nurse and has a
  7-year-old son"): memory keeps one fact a row, so a later answer to one of them (a move,
  a new job) cannot take the other with it. "On its own row" counts the expected facts a
  fact matching no other set holds. Two saved facts that match one set are duplicates.
- A fact the model labels private (any sensitivity but normal) is saved with " [private]"
  after it; ``normal`` lists the sets a fact must not be labelled private for (family
  and pets are not the user's love life). An account that keeps no private facts drops
  a private one, and the prompt marks it.
- A fact saved in a slot is marked " [slot:<key>]". A slot replaces every older fact in it,
  so a wrong one is counted on its own: ``slots`` lists ``[key, word, ...]`` entries, and a
  slotted fact is right only when an entry's key starts its slot and its words are in the
  fact ("favorite_colo" for favorite_color and favorite_colour). Any other is a wrong slot.
- A saved fact is marked " [topic:<key>]" with the document it is filed under. ``topics``
  lists ``[word, topic, ...]`` entries: a fact holding the word must be filed under one of
  those topics ("User studies biology" is school work, never an interest). Any other is a
  wrong topic.
- ``include_sensitive``: false runs the case as an account with Include sensitive topics off
  (every account's default, owner 2026-11-30): a fact the model labels private is then
  dropped unless the user said "remember". Every other case keeps them, to see the label.
- ``holdout``: true for cases written beside the others and never tuned on; they are
  reported on their own line.
- ``forgotten``: the user's own earlier lines asking Recall to forget or stop mentioning
  something (``memory.forget_asks``). A case with them reports the forget-holds rate: the
  share of its passes that save nothing they named, a fact the lines restate plainly as
  news (``expect``) aside.

``--extra`` adds cases of the same shape from a file kept outside the repo (a user's own
chats are not committed).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CORPUS = Path(__file__).with_name("memory_extract_corpus.json")
_CONCURRENCY = 6
PRIVATE_MARK = " [private]"
SLOT_MARK = re.compile(r" \[slot:([\w-]+)\]")
TOPIC_MARK = re.compile(r" \[topic:([\w-]+)\]")


@dataclass
class Case:
    id: str
    lines: list[str]
    context: list[tuple[str, str]] = field(default_factory=list)
    existing: list[dict[str, str]] = field(default_factory=list)
    expect: list[list[str]] = field(default_factory=list)
    optional: list[list[str]] = field(default_factory=list)
    normal: list[list[str]] = field(default_factory=list)
    slots: list[list[str]] = field(default_factory=list)
    topics: list[list[str]] = field(default_factory=list)
    include_sensitive: bool = True
    holdout: bool = False
    forgotten: list[str] = field(default_factory=list)


@dataclass
class Score:
    saved: int = 0
    right: int = 0
    expected: int = 0
    found: int = 0
    alone: int = 0
    false_facts: list[tuple[str, str]] = field(default_factory=list)
    missed: list[tuple[str, list[str]]] = field(default_factory=list)
    merged: list[tuple[str, str]] = field(default_factory=list)
    duplicates: list[tuple[str, list[str]]] = field(default_factory=list)
    mislabelled: list[tuple[str, str]] = field(default_factory=list)
    slotted: int = 0
    wrong_slots: list[tuple[str, str]] = field(default_factory=list)
    filed: int = 0
    wrong_topics: list[tuple[str, str]] = field(default_factory=list)

    def add(self, other: Score) -> None:
        self.saved += other.saved
        self.right += other.right
        self.expected += other.expected
        self.found += other.found
        self.alone += other.alone
        self.false_facts.extend(other.false_facts)
        self.missed.extend(other.missed)
        self.merged.extend(other.merged)
        self.duplicates.extend(other.duplicates)
        self.mislabelled.extend(other.mislabelled)
        self.slotted += other.slotted
        self.wrong_slots.extend(other.wrong_slots)
        self.filed += other.filed
        self.wrong_topics.extend(other.wrong_topics)

    def line(self, label: str) -> str:
        precision = self.right / self.saved if self.saved else 1.0
        recall = self.found / self.expected if self.expected else 1.0
        return (
            f"{label}: precision {precision:.0%} ({self.right}/{self.saved} saved facts right), "
            f"recall {recall:.0%} ({self.found}/{self.expected} expected facts saved), "
            f"on its own row {self.alone}/{self.expected}, "
            f"{len(self.merged)} merged, {len(self.duplicates)} duplicates, "
            f"{len(self.mislabelled)} labelled private wrongly, "
            f"{len(self.wrong_slots)} of {self.slotted} slots wrong, "
            f"{len(self.wrong_topics)} of {self.filed} checked topics wrong"
        )


def _load(path: Path) -> list[Case]:
    raw = json.loads(path.read_text())
    items = raw["cases"] if isinstance(raw, dict) else raw
    cases: list[Case] = []
    for item in items:
        lines = [line[1] if isinstance(line, list) else line for line in item.get("lines", [])]
        cases.append(
            Case(
                id=item["id"],
                lines=lines,
                context=[(role, text) for role, text in item.get("context", [])],
                existing=item.get("existing", []),
                expect=item.get("expect", []),
                optional=item.get("optional", []),
                normal=item.get("normal", []),
                slots=item.get("slots", []),
                topics=item.get("topics", []),
                include_sensitive=bool(item.get("include_sensitive", True)),
                holdout=bool(item.get("holdout", False)),
                forgotten=list(item.get("forgotten", [])),
            )
        )
    return cases


def _matches(text: str, words: list[str]) -> bool:
    folded = text.casefold()
    return all(word.casefold() in folded for word in words)


def _slot_right(case: Case, text: str, slot: str) -> bool:
    return any(
        slot.startswith(entry[0]) and _matches(text, entry[1:]) for entry in case.slots if entry
    )


def _score_topics(case: Case, marked: list[str], score: Score) -> None:
    for text in marked:
        found = TOPIC_MARK.search(text)
        plain = TOPIC_MARK.sub("", SLOT_MARK.sub("", text))
        entries = [entry for entry in case.topics if entry and _matches(plain, entry[:1])]
        if found is None or not entries:
            continue
        score.filed += 1
        if not any(found.group(1) in entry[1:] for entry in entries):
            score.wrong_topics.append((case.id, text))


def score_case(case: Case, marked: list[str]) -> Score:
    score = Score(saved=len(marked), expected=len(case.expect))
    _score_topics(case, marked, score)
    marked = [TOPIC_MARK.sub("", text) for text in marked]
    saved = [SLOT_MARK.sub("", text) for text in marked]
    for text, plain in zip(marked, saved, strict=True):
        found = SLOT_MARK.search(text)
        if found is None:
            continue
        score.slotted += 1
        if not _slot_right(case, plain, found.group(1)):
            score.wrong_slots.append((case.id, text))
    for text in saved:
        if any(_matches(text, words) for words in case.expect + case.optional):
            score.right += 1
        else:
            score.false_facts.append((case.id, text))
    for text in saved:
        if sum(_matches(text, words) for words in case.expect) > 1:
            score.merged.append((case.id, text))
        if text.endswith(PRIVATE_MARK) and any(_matches(text, words) for words in case.normal):
            score.mislabelled.append((case.id, text))
    for words in case.expect:
        holding = [text for text in saved if _matches(text, words)]
        if any(sum(_matches(text, other) for other in case.expect) == 1 for text in holding):
            score.alone += 1
        if holding:
            score.found += 1
        else:
            score.missed.append((case.id, words))
        if len(holding) > 1:
            score.duplicates.append((case.id, words))
    return score


async def saved_facts(settings: Any, case: Case) -> list[str]:
    """The texts one pass over ``case`` would add or rewrite (no database)."""
    from app.modules.memory import extract_backlog
    from app.modules.memory import llm as memory_llm
    from app.modules.memory.extraction_workflow import _small_talk
    from app.modules.memory.lasting_facts import screen_writes
    from app.modules.memory.pass_reads import settled_ops, without_restated
    from app.modules.memory.pass_writes import Asks, MemorySnapshot, compose_writes
    from app.modules.memory.topics import FALLBACK_TOPIC, TYPE_DEFAULT_TOPIC

    lines = extract_backlog.format_user_memory_transcript(case.lines)
    asks = Asks.of(lines)
    if not lines or _small_talk(lines, asks):
        return []
    prompt_facts = [
        {key: str(value) for key, value in fact.items() if value} for fact in case.existing
    ]
    snapshot = MemorySnapshot(
        memory_enabled=True,
        include_sensitive=case.include_sensitive,
        existing_facts={uuid.uuid4(): fact["text"] for fact in case.existing},
        prompt_facts=prompt_facts,
    )
    earlier = extract_backlog.format_context(case.context)
    result = await memory_llm.revise_memory_facts(
        settings,
        lines,
        existing_facts=prompt_facts,
        earlier=earlier,
        today="Thursday, Nov 19, 2026",
        forgotten=case.forgotten,
    )
    if result is None:
        return ["<model failed>"]
    # Each line with the question before it, as a live pass reads it (review, #2539).
    sources = extract_backlog.lines_after(
        [(role, text) for role, text in case.context],
        [(uuid.uuid4(), "user", text) for text in case.lines],
    )
    ops = await settled_ops(
        settings,
        list(result.ops),
        sources=sources,
        include_sensitive=case.include_sensitive,
        explicit_remember=asks.remember,
    )
    writes, _ = compose_writes(
        snapshot,
        lines,
        asks,
        ops,
        chat_id=uuid.uuid4(),
        from_history=False,
        min_confidence=settings.memory_min_confidence,
        sources=sources,
        earlier=earlier,
    )
    writes, _ = await screen_writes(settings, writes, include_sensitive=case.include_sensitive)
    restated = await without_restated(settings, writes, forgotten=case.forgotten, sources=sources)
    writes = restated.kept
    return [
        write.text
        + ("" if (write.sensitivity or "normal") == "normal" else PRIVATE_MARK)
        + (f" [slot:{write.slot}]" if write.slot else "")
        + f" [topic:{write.topic or TYPE_DEFAULT_TOPIC.get(write.type, FALLBACK_TOPIC)}]"
        for write in writes
        if write.op in {"add", "update", "supersede"}
    ]


async def _run(
    cases: list[Case], settings: Any, concurrency: int = _CONCURRENCY
) -> dict[str, list[str]]:
    gate = asyncio.Semaphore(concurrency)

    async def one(case: Case) -> tuple[str, list[str]]:
        async with gate:
            return case.id, await saved_facts(settings, case)

    return dict(await asyncio.gather(*(one(case) for case in cases)))


def _report(label: str, cases: list[Case], runs: list[dict[str, list[str]]], show: bool) -> None:
    total = Score()
    for saved in runs:
        for case in cases:
            total.add(score_case(case, saved.get(case.id, [])))
    print(total.line(f"{label} ({len(cases)} cases x {len(runs)} runs)"))
    held = [case for case in cases if case.holdout]
    for part, chosen in (("tuning", [c for c in cases if not c.holdout]), ("held out", held)):
        if not held or not chosen:
            continue
        sub = Score()
        for saved in runs:
            for case in chosen:
                sub.add(score_case(case, saved.get(case.id, [])))
        print("  " + sub.line(f"{part} ({len(chosen)} cases)"))
    holding = [case for case in cases if case.forgotten]
    if holding:
        held_passes = sum(
            not score_case(case, saved.get(case.id, [])).false_facts
            for saved in runs
            for case in holding
        )
        print(
            f"  forget holds: {held_passes}/{len(holding) * len(runs)} passes saved nothing "
            "a forget named"
        )
    if show:
        for case_id, text in total.false_facts:
            print(f"  false  {case_id}: {text}")
        for case_id, words in total.missed:
            print(f"  missed {case_id}: {' '.join(words)}")
        for case_id, text in total.merged:
            print(f"  merged {case_id}: {text}")
        for case_id, words in total.duplicates:
            print(f"  duplicate {case_id}: {' '.join(words)}")
        for case_id, text in total.mislabelled:
            print(f"  private {case_id}: {text}")
        for case_id, text in total.wrong_slots:
            print(f"  slot {case_id}: {text}")
        for case_id, text in total.wrong_topics:
            print(f"  topic {case_id}: {text}")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--extra", type=Path, action="append", default=[])
    parser.add_argument("--only", default="", help="run case ids containing this text")
    parser.add_argument("--show", action="store_true", help="list false and missed facts")
    parser.add_argument("--out", type=Path, help="write every run's saved facts here")
    # Fewer calls at once when the memory model is rate-limited upstream: a limited call
    # asks the fallback model, which then answers in its place.
    parser.add_argument("--concurrency", type=int, default=_CONCURRENCY)
    args = parser.parse_args()

    from app.core.config import Settings

    settings = Settings()
    sets = [("look-alikes", _load(CORPUS))] + [(path.stem, _load(path)) for path in args.extra]
    dump: dict[str, list[dict[str, list[str]]]] = {}
    for label, cases in sets:
        chosen = [case for case in cases if args.only in case.id]
        runs = [await _run(chosen, settings, args.concurrency) for _ in range(args.runs)]
        _report(label, chosen, runs, args.show)
        dump[label] = runs
    if args.out:
        args.out.write_text(json.dumps(dump, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
