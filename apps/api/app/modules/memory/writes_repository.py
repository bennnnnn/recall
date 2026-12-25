"""Conditional background writes that preserve manual memory changes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

import app.modules.memory.erase as erase
from app.models.orm import Memory, Message, User
from app.modules.conversation import history_rag
from app.modules.memory.fact_quality import is_learning_line
from app.modules.memory.fading import faded_row, link_faded
from app.modules.memory.ops import (
    ACTIVE_STATUS,
    EXPLICIT_IMPORTANCE,
    MEMORY_FULL,
    MUTED_STATUS,
    SUPERSEDED_STATUS,
    exact_fact,
    grows_past_cap,
    match_fact,
    normalize_memory_text,
)
from app.modules.memory.slots import answered_slot
from app.modules.memory.topics import LEGACY_AREA_PREFIX, TYPE_DEFAULT_TOPIC, fact_topic

# The ops that take a fact away; each names it exactly (``_matched``).
_REMOVING_OPS = frozenset({"delete"})


@dataclass(frozen=True)
class MemoryFactWrite:
    op: str
    type: str
    text: str
    confidence: float
    sensitivity: str = "normal"
    importance: float = 0.5
    match_text: str | None = None
    source_chat_id: UUID | None = None
    source_message_id: UUID | None = None
    # The user's words in that message that state the fact (``Memory.source_quote``).
    source_quote: str | None = None
    # Memory document; None keeps a matched fact's topic, or the type's default.
    topic: str | None = None
    # The one thing a single-valued fact sets; other active facts in it are retired.
    slot: str | None = None
    # A delete for a fact gone stale (``texts_to_drop``): housekeeping, never the
    # user's removal, so its chat snippets stay even in a pass the user edited.
    stale: bool = False


async def lock_memory_enabled(session: AsyncSession, user_id: UUID) -> bool:
    """Serialize the short write phase with account toggle/deletion commits."""
    result = await session.execute(
        select(User.memory_enabled).where(User.id == user_id).with_for_update()
    )
    return bool(result.scalar_one_or_none())


def _revived(fact: Memory, write: MemoryFactWrite, facts: list[Memory], cap: int) -> bool | None:
    """Whether the user's own "remember …" (chat or instruct) brings back a muted fact.

    The Memory page shows no muted fact and has no Unmute (owner, 2026-12-05), so the user
    saying it again is the way back: it is used again, unless memory is full (None). A fact
    the model alone says again stays muted, recheck's verdict standing."""
    if fact.status != MUTED_STATUS or write.importance < EXPLICIT_IMPORTANCE:
        return False
    if grows_past_cap(facts, answered_slot(write.slot, fact.text), cap):
        return None
    fact.status = ACTIVE_STATUS
    return True


def _snapshot_ok(fact: Memory, expected_facts: dict[UUID, str] | None) -> bool:
    if expected_facts is None:
        return True
    prior = expected_facts.get(fact.id)
    return prior is not None and prior == fact.text


async def apply_fact_ops(
    session: AsyncSession,
    user_id: UUID,
    writes: list[MemoryFactWrite],
    expected_facts: dict[UUID, str] | None,
    *,
    active_cap: int,
    applied: list[str] | None = None,
    forgotten_at: datetime | None = None,
) -> list[UUID]:
    """Apply add/update/supersede/delete. Returns ids whose text changed.

    The caller owns commit and rollback. When ``expected_facts`` is set, a
    late background write is skipped if the matched row's text changed.
    ``applied`` collects the op of every write that took effect, and ``MEMORY_FULL`` for
    an add the active-fact cap refused (``ops.grows_past_cap``).
    ``forgotten_at``: the user removed these facts ("forget ...", a hand edit), and when: the
    past-chat snippets that repeat each go too, and what was said before it is not indexed
    later. None: the memory model's own housekeeping keeps
    chat history; the snippets near a routine fact are often a whole unrelated chat.
    """
    if not writes:
        return []
    # Every rule below reads active facts, and an add's exact match a muted one too; a
    # superseded row is history no write reads (each one was loaded, every write, forever).
    facts, faded = await _load_facts(
        session, user_id, with_faded=any(write.op == "delete" for write in writes)
    )
    touched: list[UUID] = []

    for write in writes:
        op = write.op
        clean = normalize_memory_text(write.text) if write.text else ""
        if op == "add":
            if not clean:
                continue
            existing = exact_fact(facts, clean)
            if existing is not None:
                revived = _revived(existing, write, facts, active_cap)
                if revived is None:
                    _note(applied, MEMORY_FULL)
                    continue
                if not revived and not _snapshot_ok(existing, expected_facts):
                    continue
                _apply_update(existing, write, clean)
                _retire_same_slot(facts, existing)
                touched.append(existing.id)
                _note(applied, op)
                continue
            if grows_past_cap(facts, answered_slot(write.slot, clean), active_cap):
                _note(applied, MEMORY_FULL)
                continue
            row = _new_fact(user_id, write, clean, _write_topic(write))
            session.add(row)
            await session.flush()
            await link_faded(session, row)
            facts.append(row)
            _retire_same_slot(facts, row)
            touched.append(row.id)
            _note(applied, op)
            continue

        needle = write.match_text or write.text
        matched = _matched(facts, write, needle)
        if matched is None and op == "delete":
            matched = _faded_named(faded, needle)
        if matched is None or not _snapshot_ok(matched, expected_facts):
            continue
        if op == "delete":
            asked_at = None if write.stale else forgotten_at
            removed = await _delete_with_copies(session, user_id, matched, faded, asked_at)
            facts = [fact for fact in facts if fact.id not in removed]
            faded = [fact for fact in faded if fact.id not in removed]
            _note(applied, op)
            continue
        if op == "update":
            if not clean:
                continue
            _apply_update(matched, write, clean)
            _retire_same_slot(facts, matched)
            touched.append(matched.id)
            _note(applied, op)
            continue
        if op == "supersede":
            if not clean:
                continue
            # Keep the old fact's document unless the type changed with it. An old area's
            # fact is filed by its type as it is replaced (a project's under side projects),
            # so its type still follows its topic.
            keeps_page = matched.type == write.type and not _legacy_area(matched)
            topic = write.topic or (fact_topic(matched) if keeps_page else _write_topic(write))
            replacement = _new_fact(user_id, write, clean, topic)
            session.add(replacement)
            await session.flush()
            _supersede(matched, replacement)
            facts.append(replacement)
            _retire_same_slot(facts, replacement)
            touched.append(replacement.id)
            _note(applied, op)
    return list(dict.fromkeys(touched))


async def _load_facts(
    session: AsyncSession, user_id: UUID, *, with_faded: bool
) -> tuple[list[Memory], list[Memory]]:
    """The facts every rule reads (active, and muted for an add's exact match), and for a
    batch that deletes, the faded ones (``memory.fading``): a faded fact is only ever deleted,
    so a forget reaches it while no add, update or cap reads it (review of #3012). A fact a
    newer one replaced is history no write reads."""
    shown = Memory.status.in_((ACTIVE_STATUS, MUTED_STATUS))
    result = await session.execute(
        select(Memory).where(
            Memory.user_id == user_id, or_(shown, faded_row()) if with_faded else shown
        )
    )
    loaded = list(result.scalars().all())
    faded = [fact for fact in loaded if fact.status == SUPERSEDED_STATUS]
    return [fact for fact in loaded if fact.status != SUPERSEDED_STATUS], faded


async def _delete_with_copies(
    session: AsyncSession,
    user_id: UUID,
    fact: Memory,
    faded: list[Memory],
    forgotten_at: datetime | None,
) -> set[UUID]:
    """Delete ``fact``, and its faded copies with it: one an update or an edit left unlinked
    kept the fact in the export and the forget's "nothing removed" (review of #3012).
    ``forgotten_at``: when the user asked for it, None when they did not."""
    purge = forgotten_at is not None
    removed = await erase.delete_fact_rows(session, user_id, fact.id, purge=purge)
    for copy in _faded_copies(faded, fact.text, removed):
        removed |= await erase.delete_fact_rows(session, user_id, copy.id, purge=purge)
    if forgotten_at is not None:
        # Before the commit, under the user's row: an index store waiting on it reads this next.
        # Rolled back, it only leaves turns said before it out of recall.
        await history_rag.note_forget(user_id, forgotten_at)
    return removed


def _faded_copies(faded: list[Memory], text: str, removed: set[UUID]) -> list[Memory]:
    """The faded facts saying ``text`` that a delete has not removed yet."""
    wanted = normalize_memory_text(text).lower()
    return [
        f for f in faded if f.id not in removed and normalize_memory_text(f.text).lower() == wanted
    ]


def _faded_named(faded: list[Memory], needle: str) -> Memory | None:
    """The faded fact a delete names exactly, as a delete names any fact."""
    wanted = normalize_memory_text(needle).lower()
    return next((f for f in faded if normalize_memory_text(f.text).lower() == wanted), None)


def _matched(facts: list[Memory], write: MemoryFactWrite, needle: str) -> Memory | None:
    """The fact a write names. A delete names one exactly: "User uses React" must
    never remove "User uses React Native and FastAPI", as a match inside its text did
    (pre-launch review). A change may name it by part of its text, its own type first."""
    if write.op in _REMOVING_OPS:
        return exact_fact(facts, needle)
    return match_fact(facts, memory_type=write.type, match_text=needle) or match_fact(
        facts, memory_type=None, match_text=needle
    )


def _new_fact(user_id: UUID, write: MemoryFactWrite, clean: str, topic: str) -> Memory:
    return Memory(
        user_id=user_id,
        type=write.type,
        topic=topic,
        text=clean,
        confidence=write.confidence,
        status=ACTIVE_STATUS,
        sensitivity=write.sensitivity,
        importance=write.importance,
        last_confirmed_at=datetime.now(UTC),
        source_chat_id=write.source_chat_id,
        source_message_id=write.source_message_id,
        source_quote=write.source_quote,
        slot=answered_slot(write.slot, clean),
    )


def _supersede(old: Memory, new: Memory) -> None:
    old.status = SUPERSEDED_STATUS
    old.superseded_at = datetime.now(UTC)
    old.superseded_by_id = new.id


def _retire_same_slot(facts: list[Memory], fact: Memory) -> None:
    """A single-valued fact replaces every other active one in its slot: a second home,
    school year or marriage never stays beside it. A muted fact stays muted.

    Only facts that answer the slot count (``slots.answered_slot``): one filed there by
    mistake ("User earns 200k" under name, saved before the check) neither replaces the
    user's name nor is replaced by it."""
    slot = answered_slot(fact.slot, fact.text)
    if slot is None or fact.status != ACTIVE_STATUS:
        return
    for other in facts:
        if (
            other.id != fact.id
            and other.status == ACTIVE_STATUS
            and other.slot == slot
            and answered_slot(other.slot, other.text) == slot
        ):
            _supersede(other, fact)


def _note(applied: list[str] | None, op: str) -> None:
    if applied is not None:
        applied.append(op)


def _legacy_area(fact: Memory) -> bool:
    return str(fact.topic or "").startswith(LEGACY_AREA_PREFIX)


def _write_topic(write: MemoryFactWrite) -> str:
    return write.topic or TYPE_DEFAULT_TOPIC.get(write.type, "notes")


def _kept_sensitivity(saved: str | None, written: str) -> str:
    """A private label is never undone by a rewrite of the fact: the memory model that writes
    it again cannot see a private fact with the switch off, so its ``normal`` would put the
    fact back in use (review, #2868). ``highly_sensitive`` is never lowered to another topic."""
    saved = saved or "normal"
    if saved == "highly_sensitive" or (saved != "normal" and written == "normal"):
        return saved
    return written


def _apply_update(fact: Memory, write: MemoryFactWrite, clean: str) -> None:
    if clean != fact.text:
        fact.embedding = None
        fact.embedding_text_hash = None
    if write.topic and write.topic != fact.topic:
        # The model moved this fact to another document.
        fact.topic = write.topic
        fact.type = write.type
    fact.text = clean
    fact.confidence = write.confidence
    fact.sensitivity = _kept_sensitivity(fact.sensitivity, write.sensitivity)
    fact.importance = write.importance
    fact.last_confirmed_at = datetime.now(UTC)
    if write.source_chat_id is not None:
        fact.source_chat_id = write.source_chat_id
    if write.source_message_id is not None:
        fact.source_message_id = write.source_message_id
        fact.source_quote = write.source_quote
    # A slot the new text does not answer is cleared: "User earns 200k" filed under name
    # before the check keeps no name slot once it is reworded (review, #2539).
    fact.slot = answered_slot(write.slot or fact.slot, clean)
    fact.updated_at = datetime.now(UTC)


async def retire_near_duplicates(
    session: AsyncSession,
    user_id: UUID,
    fact_ids: list[UUID],
    *,
    min_similarity: float,
    new_wins: bool = True,
    by_age: bool = False,
) -> int:
    """Of a new fact (``fact_ids``) and an active one it says again in other words, one
    is superseded by the other, which keeps the higher importance: the older one, or with
    ``new_wins`` False (an earlier chat's lines only fill gaps) the new one. Returns how
    many were retired.

    ``by_age``: the facts just got their vector late (a backfill), so "new" says nothing
    of which was said last; they are compared with each other too. Of each pair the one
    said last stays (``_said_later_first``), and a pair whose order is unclear stays whole.

    The caller owns the commit. Lesson lines are the lesson job's and never retired.
    """
    if not fact_ids:
        return 0
    new, old = aliased(Memory), aliased(Memory)
    others = old.id != new.id if by_age else old.id.notin_(fact_ids)
    result = await session.execute(
        select(new.id, old.id)
        .join(old, old.user_id == new.user_id)
        .where(
            new.user_id == user_id,
            new.id.in_(fact_ids),
            new.status == ACTIVE_STATUS,
            new.embedding.isnot(None),
            others,
            old.status == ACTIVE_STATUS,
            old.embedding.isnot(None),
            new.embedding.cosine_distance(old.embedding) <= 1 - min_similarity,
        )
    )
    retired = 0
    said_at: dict[UUID, datetime | None] = {}
    for new_id, old_id in result.all():
        kept, gone = await session.get(Memory, new_id), await session.get(Memory, old_id)
        if by_age:
            ordered = await _said_later_first(session, kept, gone, said_at)
            if ordered is None:
                continue
            kept, gone = ordered
        elif not new_wins:
            kept, gone = gone, kept
        # A pair met again (one fact near two others) after one of them went is skipped.
        if (
            kept is None
            or gone is None
            or ACTIVE_STATUS != kept.status
            or ACTIVE_STATUS != gone.status
        ):
            continue
        if is_learning_line(gone.text) or is_learning_line(kept.text):
            continue
        if gone.importance is not None and (kept.importance or 0) < gone.importance:
            kept.importance = gone.importance
        kept.slot = answered_slot(kept.slot, kept.text) or answered_slot(gone.slot, kept.text)
        _supersede(gone, kept)
        retired += 1
    return retired


async def _said_later_first(
    session: AsyncSession,
    first: Memory | None,
    second: Memory | None,
    said_at: dict[UUID, datetime | None],
) -> tuple[Memory, Memory] | None:
    """The pair as (kept, retired), the one the user said last kept; None when that is
    unclear, and both stay.

    Two clocks say when: ``last_confirmed_at``, set whenever the fact's text is written
    (an ``update`` op and a hand edit included; ``created_at`` is not) or a message says a
    fading fact again (``fading.confirm_said_again``), and the time of the message it
    quotes. One message near two facts gives both the same ``last_confirmed_at``: then the
    message clock alone decides (review of #3012). A history-scan fact is written now from
    an old message, so the message's time keeps it from beating a fact the user said since
    (the scan only fills gaps); a hand edit keeps the message it once quoted, so the
    write's time counts too.
    One fact is later only on both clocks. ``said_at`` caches message times for the call.
    """
    if first is None or second is None:
        return None
    first_said = await _said(session, first, said_at)
    second_said = await _said(session, second, said_at)
    if first.last_confirmed_at > second.last_confirmed_at and first_said >= second_said:
        return first, second
    if second.last_confirmed_at > first.last_confirmed_at and second_said >= first_said:
        return second, first
    if first.last_confirmed_at == second.last_confirmed_at and first_said != second_said:
        return (first, second) if first_said > second_said else (second, first)
    return None


async def _said(
    session: AsyncSession, fact: Memory, said_at: dict[UUID, datetime | None]
) -> datetime:
    """When the user said the words the fact quotes: its source message's time, or with
    none (a hand edit, a deleted chat) when its text was last written."""
    source = fact.source_message_id
    if source is not None and source not in said_at:
        said_at[source] = await session.scalar(
            select(Message.created_at).where(Message.id == source)
        )
    sent = said_at.get(source) if source is not None else None
    return sent if sent is not None else fact.last_confirmed_at


async def update_embedding_if_current(
    session: AsyncSession,
    user_id: UUID,
    memory_id: UUID,
    text: str,
    embedding: list[float],
    embedding_text_hash: str,
    *,
    commit: bool = True,
) -> None:
    await session.execute(
        update(Memory)
        .where(Memory.id == memory_id, Memory.user_id == user_id, Memory.text == text)
        .values(
            embedding=embedding,
            embedding_text_hash=embedding_text_hash,
        )
        .execution_options(synchronize_session=False)
    )
    if commit:
        await session.commit()
