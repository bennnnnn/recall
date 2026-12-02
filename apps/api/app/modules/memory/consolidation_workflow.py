"""Consolidate near-duplicate atomic memory facts.

Two facts merge only when they say one thing: the merge model says so (``same``), their
slots agree, and the merged sentence keeps the names and numbers of both. Anything else
keeps both: "allergic to peanuts and carries an EpiPen" and the same with shellfish read
alike, and the shellfish allergy was deleted when the merge fell back to the newer fact
(pre-launch review). A pair judged two things is recorded and not asked about again
(``distinct_pairs``).
"""

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import SessionLocal
from app.models.orm import Memory
from app.modules.memory import distinct_pairs
from app.modules.memory import llm as memory_llm
from app.modules.memory import repository as memories_repo
from app.modules.memory.apply import apply_memory_facts
from app.modules.memory.consolidation import (
    accept_memory_section_rewrite,
    consolidation_rewrite_preserves_facts,
    duplicate_pairs,
    facts_need_consolidation,
    pair_key,
)
from app.modules.memory.fact_quality import FactView, texts_to_drop
from app.modules.memory.facts import is_active_memory
from app.modules.memory.locks import (
    acquire_memory_write_lock,
    keep_memory_write_lock,
    release_memory_write_lock,
    stop_keeping,
    unless_user_waits,
)
from app.modules.memory.ops import importance_value, normalize_memory_text
from app.modules.memory.slots import answered_slot
from app.modules.memory.switch import memory_switch_on
from app.modules.memory.writes_repository import MemoryFactWrite
from app.repositories import users as users_repo

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Pair:
    keep_text: str
    drop_text: str
    memory_type: str
    # The question each fact answers (``slots.answered_slot``): two answers to different
    # questions are never one fact.
    keep_slot: str | None = None
    drop_slot: str | None = None
    # What the merged fact keeps of both: the higher importance (a "remember …" stays
    # asked for) and a private label if either had one.
    importance: float = 0.5
    sensitivity: str = "normal"

    @property
    def exact(self) -> bool:
        return normalize_memory_text(self.keep_text).lower() == (
            normalize_memory_text(self.drop_text).lower()
        )


def _slot(fact: Memory) -> str | None:
    return answered_slot(fact.slot, fact.text)


def _stricter(first: str | None, second: str | None) -> str:
    """A private label (anything but "normal") wins, so a merge never unmarks a fact."""
    return next((label for label in (first, second) if label and label != "normal"), "normal")


def _duplicate_pairs(facts: list[Memory], distinct: frozenset[str] = frozenset()) -> list[_Pair]:
    """The pairs to merge, by the one rule (``consolidation.duplicate_pairs``), the newest kept."""
    return [
        _Pair(
            keep_text=keeper.text,
            drop_text=extra.text,
            memory_type=keeper.type,
            keep_slot=_slot(keeper),
            drop_slot=_slot(extra),
            importance=max(importance_value(keeper), importance_value(extra)),
            sensitivity=_stricter(
                getattr(keeper, "sensitivity", None), getattr(extra, "sensitivity", None)
            ),
        )
        for keeper, extra in duplicate_pairs(
            facts,
            newest=lambda fact: fact.last_confirmed_at or fact.updated_at,
            distinct=distinct,
        )
    ]


async def _load_pairs(
    session: AsyncSession, user_id: UUID, distinct: frozenset[str]
) -> tuple[dict[UUID, str], list[_Pair], list[str]] | None:
    user = await users_repo.get_by_id(session, user_id)
    if user is None or not memory_switch_on(user):
        return None
    existing = await memories_repo.list_for_user(
        session, user_id, include_muted=False, include_superseded=False
    )
    if not existing or not facts_need_consolidation(existing, distinct=distinct):
        return None
    drops = texts_to_drop(
        [
            FactView(text=fact.text, confirmed_at=fact.last_confirmed_at)
            for fact in existing
            if is_active_memory(fact)
        ]
    )
    return {fact.id: fact.text for fact in existing}, _duplicate_pairs(existing, distinct), drops


async def consolidate_user_memory_sections(
    settings: Settings,
    *,
    user_id: UUID,
) -> bool | str:
    """Return ``skipped_lock`` when a caller should retry after backoff."""
    try:
        lock_token = await acquire_memory_write_lock(user_id)
        if not lock_token:
            logger.info(
                "Memory consolidation skipped: write lock held for user_id=%s",
                user_id,
            )
            return "skipped_lock"
        keeper = keep_memory_write_lock(user_id, lock_token)
        try:
            distinct = await distinct_pairs.read(user_id)
            async with SessionLocal() as session:
                loaded = await _load_pairs(session, user_id, distinct)
            if loaded is None:
                return False
            expected, pairs, drops = loaded
            # A forget the user waits on stops the merges: they run again later.
            finished, merged = await unless_user_waits(
                user_id,
                _merged_summaries(settings, pairs),
                after_seconds=settings.memory_pass_yield_seconds,
            )
            if not finished or merged is None:
                return "skipped_lock"
            summaries = merged
            await distinct_pairs.remember(
                user_id,
                (
                    pair_key(pair.keep_text, pair.drop_text)
                    for pair, summary in zip(pairs, summaries, strict=True)
                    if summary is None
                ),
            )
            writes = _consolidation_writes(pairs, summaries, drops)
            if not writes:
                return False
            await apply_memory_facts(
                settings,
                user_id=user_id,
                writes=writes,
                session_factory=SessionLocal,
                memories=memories_repo,
                expected_facts=expected,
            )
            return True
        finally:
            stop_keeping(keeper)
            await release_memory_write_lock(user_id, lock_token)
    except Exception:
        logger.exception("Memory consolidation failed for user_id=%s", user_id)
        raise


async def _merged_summaries(settings: Settings, pairs: list[_Pair]) -> list[str | None]:
    return [await _merged_summary(settings, pair) for pair in pairs]


async def _merged_summary(settings: Settings, pair: _Pair) -> str | None:
    """The kept fact's text once the dropped one is merged in; None to keep both.

    The model decides whether the two say one thing; the server holds it to their slots
    and to the names and numbers of both. A merge that fails any of it, or no answer at
    all, keeps both: deleting one of two different facts loses what the user said.
    """
    if pair.exact:
        return pair.keep_text
    if pair.keep_slot != pair.drop_slot:
        return None
    # Newer first: the merge prompt keeps the first fact on a conflict.
    merged = await memory_llm.merge_memory_section(
        settings,
        section_type=pair.memory_type,
        prior_text=f"{pair.keep_text} {pair.drop_text}",
    )
    if merged is None or not merged.same:
        return None
    accepted = accept_memory_section_rewrite(
        section_type=pair.memory_type,
        prior=pair.keep_text,
        summary=merged.summary,
        confidence=merged.confidence,
        min_confidence=settings.memory_min_confidence,
        enforce_length_floor=False,
    )
    if accepted is None or not consolidation_rewrite_preserves_facts(pair.drop_text, accepted):
        return None
    return accepted


def _consolidation_writes(
    pairs: list[_Pair], summaries: list[str | None], drops: list[str]
) -> list[MemoryFactWrite]:
    """Rewrite each kept fact to its summary, then delete the duplicates and stale facts.
    A pair with no summary is two facts: both stay."""
    writes: list[MemoryFactWrite] = []
    dropped: set[str] = set()
    for pair, summary in zip(pairs, summaries, strict=True):
        if summary is None:
            continue
        if normalize_memory_text(summary) != normalize_memory_text(pair.keep_text):
            writes.append(
                MemoryFactWrite(
                    op="update",
                    type=pair.memory_type,
                    text=summary,
                    confidence=0.9,
                    sensitivity=pair.sensitivity,
                    importance=pair.importance,
                    match_text=pair.keep_text,
                )
            )
        writes.append(_delete(pair.drop_text, pair.memory_type))
        dropped.add(pair.drop_text)
    for text in drops:
        if text not in dropped:
            dropped.add(text)
            writes.append(_delete(text, "fact"))
    return writes


def _delete(text: str, memory_type: str) -> MemoryFactWrite:
    return MemoryFactWrite(op="delete", type=memory_type, text="", confidence=1.0, match_text=text)
