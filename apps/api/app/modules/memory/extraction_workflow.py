"""Extract and persist atomic memory facts from a chat transcript."""

import logging
from dataclasses import dataclass, replace
from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import SessionLocal
from app.models.orm import User
from app.modules.conversation.history_rag import learned_after
from app.modules.memory import llm as memory_llm
from app.modules.memory import repository as memories_repo
from app.modules.memory.apply import apply_memory_facts
from app.modules.memory.extract_backlog import (
    PassLines,
    before_ask,
    clear_failed_extract_passes,
    expand_memory_extract_transcript,
    format_context,
    history_chat_transcript,
    note_failed_extract_pass,
    stamp_extract_cursor,
)
from app.modules.memory.fact_quality import FactView
from app.modules.memory.facts import without_unasked_private
from app.modules.memory.forget_asks import forget_asks, note_forget_ask, retire_forget_ask
from app.modules.memory.lasting_facts import screen_writes
from app.modules.memory.locks import (
    acquire_memory_write_lock,
    keep_memory_write_lock,
    release_memory_write_lock,
    stop_keeping,
    unless_user_waits,
)
from app.modules.memory.pass_reads import (
    ForgetChanges,
    Restated,
    forget_changes,
    settled_ops,
    without_restated,
)
from app.modules.memory.pass_writes import (
    Asks,
    MemorySnapshot,
    compose_writes,
    is_story,
    told_as_story,
    without_reset_requests,
)
from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult
from app.modules.memory.slots import answered_slot
from app.modules.memory.switch import memory_switch_on, sensitive_memory_on
from app.modules.memory.text import is_memory_candidate
from app.modules.memory.topics import (
    fact_topic,
)
from app.modules.memory.writes_repository import MemoryFactWrite
from app.repositories import users as users_repo

logger = logging.getLogger(__name__)

# ``skipped_lock``: memory was busy (or the pass gave way to a forget the user waits on),
# retry after a backoff. ``model_failed``: the model gave no usable answer, so these lines
# were not read.
ExtractOutcome = Literal["skipped_lock", "model_failed"] | None


async def load_memory_snapshot(
    session: AsyncSession,
    user_id: UUID,
) -> MemorySnapshot:
    user = await users_repo.get_by_id(session, user_id)
    if user is None or not memory_switch_on(user):
        return MemorySnapshot(
            memory_enabled=False,
            include_sensitive=False,
            existing_facts={},
            prompt_facts=[],
        )
    # The user edits their own memory on its page, private facts included: it shows them.
    return await _snapshot(session, user, all_to_model=True)


async def _snapshot(
    session: AsyncSession, user: User, *, facts: bool = True, all_to_model: bool = False
) -> MemorySnapshot:
    """What the pass reads of the user's memory; ``facts`` False leaves the saved facts
    unread (lines no pass sends to the model need none).

    With Include sensitive topics off, the memory model reads no private fact the user
    did not ask to keep (B2, pre-launch review): the switch keeps them out of every model
    call, a background pass's too. ``existing_facts`` keeps them, so "forget my
    diagnosis" still finds and deletes the row. ``all_to_model``: a plain-words edit on
    the Memory page, where the user sees and edits every fact; it reads the faded ones too,
    so "forget my invoicing app" there reaches one as the chat's forget does (review of
    #3012). A write reads a faded fact only to delete it (``writes_repository``).
    """
    existing = (
        await memories_repo.list_for_user(
            session,
            user.id,
            include_muted=False,
            include_superseded=False,
            include_faded=all_to_model,
        )
        if facts
        else []
    )
    private_ok = all_to_model or sensitive_memory_on(user)
    shown = existing if private_ok else without_unasked_private(existing)
    return MemorySnapshot(
        # Read with the facts: only lines the model sees need what it must not learn back.
        forgotten=await forget_asks(user.id) if facts else (),
        memory_enabled=True,
        include_sensitive=sensitive_memory_on(user),
        existing_facts={memory.id: memory.text for memory in existing},
        # No id: an op names the fact it changes by its text (``match_text``), and a
        # row id cost the prompt about 28 tokens a fact.
        prompt_facts=[
            {
                "type": memory.type,
                "topic": fact_topic(memory),
                "text": memory.text,
                # Only a fact that answers one: the model reuses it for a newer answer,
                # and a slot filed by mistake must not teach it the mistake.
                **({"slot": slot} if (slot := answered_slot(memory.slot, memory.text)) else {}),
            }
            for memory in shown
        ],
        edited_at=learned_after(user),
        profile_name=user.name,
        active_facts=tuple(
            FactView(
                text=memory.text,
                confirmed_at=memory.last_confirmed_at,
            )
            for memory in existing
        ),
        user_timezone=user.timezone,
        locale=user.locale,
    )


async def extract_and_store_memories(
    settings: Settings,
    *,
    user_id: UUID,
    chat_id: UUID,
    transcript: str,
) -> ExtractOutcome:
    """Learn from a chat's unread user lines (``transcript`` is the fallback), none written
    before the user's last hand edit to memory: a "forget that" stamps it just before its
    own line, so the line it forgets is never read again, even by the pass that gave way
    to it."""
    return await _extract_pass(
        settings,
        user_id=user_id,
        chat_id=chat_id,
        transcript=transcript,
        from_history=False,
    )


async def extract_history_chat(
    settings: Settings, *, user_id: UUID, chat_id: UUID
) -> ExtractOutcome:
    """Learn from one past chat's recent user lines, for the history scan.

    Old lines only fill gaps: saved facts may be newer, so none is changed or
    removed. Lines from before the user's last hand edit are not read, so the
    pass cannot bring back what they removed. The chat's live cursor and retry
    count are left alone.
    """
    return await _extract_pass(
        settings, user_id=user_id, chat_id=chat_id, transcript="", from_history=True
    )


async def _extract_pass(
    settings: Settings,
    *,
    user_id: UUID,
    chat_id: UUID,
    transcript: str,
    from_history: bool,
) -> ExtractOutcome:
    try:
        lock_token = await acquire_memory_write_lock(user_id)
        if not lock_token:
            logger.info(
                "Memory extraction skipped: write lock held for user_id=%s",
                user_id,
            )
            return "skipped_lock"
        keeper = keep_memory_write_lock(user_id, lock_token)
        try:
            return await _locked_pass(
                settings,
                user_id=user_id,
                chat_id=chat_id,
                transcript=transcript,
                from_history=from_history,
            )
        finally:
            stop_keeping(keeper)
            await release_memory_write_lock(user_id, lock_token)
    except Exception:
        logger.exception("Memory extraction failed for user_id=%s", user_id)
        raise


@dataclass(frozen=True)
class _PassInput:
    """What a pass reads under the write lock: the snapshot and the unread user lines."""

    snapshot: MemorySnapshot
    read: PassLines

    @property
    def lines(self) -> str:
        return self.read.transcript

    @property
    def cursor(self) -> str | None:
        """Where the live cursor moves once these lines are read; None for the history scan."""
        return self.read.cursor

    @property
    def context(self) -> str:
        """The chat before these lines, for the model: context, never a source of facts."""
        return format_context(self.read.context)

    @property
    def earlier(self) -> str:
        """The last exchange before these lines: what a lone "forget that" points at."""
        return format_context(self.read.context[-2:])


async def _locked_pass(
    settings: Settings,
    *,
    user_id: UUID,
    chat_id: UUID,
    transcript: str,
    from_history: bool,
) -> ExtractOutcome:
    """One pass under the user's write lock: read, ask the model, write, move the cursor."""
    read = await _read_pass_input(user_id, chat_id, transcript, from_history=from_history)
    if read is None:
        return None
    if not read.lines.strip():
        await _stamp(user_id, chat_id, read.cursor)
        return None
    asks = Asks.of(read.lines)
    if _small_talk(read.lines, asks):
        # Small talk only: nothing to learn, but the lines are read. Moving
        # the cursor keeps a run of "ok"s from hiding every later line.
        await _stamp(user_id, chat_id, read.cursor)
        logger.info("memory_extract_yield user_id=%s applied=0 skipped=candidate", user_id)
        return None
    result, outcome, advance = await _ask_model(
        settings, read, user_id=user_id, chat_id=chat_id, from_history=from_history
    )
    if outcome == "skipped_lock":
        # Gave way to a forget: nothing written, the cursor where it was.
        return outcome
    ops = told_as_story(result) if result is not None else []
    # A stray delete gone, a plan's finance label settled, and a private fact kept when its
    # line asks to keep it in any language (``pass_reads``). A forget waiting stops it.
    finished, settled = await unless_user_waits(
        user_id,
        settled_ops(
            settings,
            ops,
            sources=read.read.sources,
            include_sensitive=read.snapshot.include_sensitive,
            explicit_remember=asks.remember,
        ),
        after_seconds=settings.memory_pass_yield_seconds,
    )
    if not finished or settled is None:
        return "skipped_lock"
    ops = settled
    writes, skipped = compose_writes(
        read.snapshot,
        read.lines,
        asks,
        ops,
        chat_id=chat_id,
        from_history=from_history,
        min_confidence=settings.memory_min_confidence,
        sources=read.read.sources,
        earlier=read.earlier,
        told_story=result is not None and is_story(result),
    )
    # Each fact's own sentence, read again: no mood or dare is saved, and nothing sexual
    # the account keeps out (``lasting_facts``). A forget waiting on the lock stops it too.
    finished, screened_writes = await unless_user_waits(
        user_id,
        _screened(settings, writes, read),
        after_seconds=settings.memory_pass_yield_seconds,
    )
    if not finished or screened_writes is None:
        return "skipped_lock"
    restated, screened = screened_writes
    writes = restated.kept
    skipped += screened
    changes = (
        None if from_history else await _forget_changes(settings, user_id, ops, restated.news, read)
    )
    if writes:
        await apply_memory_facts(
            settings,
            user_id=user_id,
            writes=writes,
            session_factory=SessionLocal,
            memories=memories_repo,
            # A history add that matches a saved fact leaves it as it is.
            expected_facts={} if from_history else read.snapshot.existing_facts,
            manual_edit=asks.edits and not from_history,
            # When the line asking was said: a turn since is still read and indexed.
            edited_at=before_ask(read.read, lambda line: Asks.of(line).edits),
            new_wins=not from_history,
        )
        logger.info(
            "memory_extract_yield user_id=%s applied=%s skipped=%s", user_id, len(writes), skipped
        )
    else:
        logger.info("memory_extract_yield user_id=%s applied=0 skipped=empty", user_id)
    if changes is not None:
        await _hold_forgets(user_id, changes)
    if advance:
        await _stamp(user_id, chat_id, read.cursor)
    return outcome


async def _forget_changes(
    settings: Settings,
    user_id: UUID,
    ops: list[MemoryFactOp],
    news: list[MemoryFactWrite],
    read: _PassInput,
) -> ForgetChanges | None:
    """A forget the rules did not read, that the model's delete did, holds from now on;
    one whose subject the user told again as news holds no more. A forget waiting on the
    lock stops these reads (None), and the writes still go."""
    _, changes = await unless_user_waits(
        user_id,
        forget_changes(
            settings, ops, news, forgotten=read.snapshot.forgotten, sources=read.read.sources
        ),
        after_seconds=settings.memory_pass_yield_seconds,
    )
    return changes


async def _hold_forgets(user_id: UUID, changes: ForgetChanges) -> None:
    """Start and end the holds a pass found (``forget_asks``), after its writes."""
    for line in changes.retired:
        await retire_forget_ask(user_id, line)
    for line in changes.noted:
        await note_forget_ask(user_id, line)


async def _screened(
    settings: Settings, writes: list[MemoryFactWrite], read: _PassInput
) -> tuple[Restated, int]:
    """The writes each fact's own sentence keeps (``lasting_facts``), without a passing
    restatement of what the user asked to forget (``pass_reads``); how many went."""
    kept, screened = await screen_writes(
        settings, writes, include_sensitive=read.snapshot.include_sensitive
    )
    restated = await without_restated(
        settings, kept, forgotten=read.snapshot.forgotten, sources=read.read.sources
    )
    return restated, screened + restated.gone


def _small_talk(lines: str, asks: Asks) -> bool:
    """Lines with nothing to learn: the pass moves past them without the model."""
    return not asks.remember and not asks.forget and not is_memory_candidate(lines)


async def _read_pass_input(
    user_id: UUID,
    chat_id: UUID,
    transcript: str,
    *,
    from_history: bool,
) -> _PassInput | None:
    """The snapshot and the lines to read; None when memory is off.

    The saved facts are read only for lines the model will see: a "thanks" or an "ok"
    read the user's every fact (up to 150) for nothing.
    """
    async with SessionLocal() as session:
        user = await users_repo.get_by_id(session, user_id)
        if user is None or not memory_switch_on(user):
            return None
        if from_history:
            # Read under the write lock, so a hand edit cannot land
            # between this cut-off and the writes below.
            read = await history_chat_transcript(session, chat_id, newer_than=learned_after(user))
        else:
            read = await expand_memory_extract_transcript(
                session,
                user_id=user_id,
                chat_id=chat_id,
                fallback_transcript=transcript,
                # Read under the write lock, like the history scan's cut-off.
                newer_than=learned_after(user),
            )
        lines = without_reset_requests(read.transcript)
        read = replace(read, transcript=lines)
        facts = bool(lines.strip()) and not _small_talk(lines, Asks.of(lines))
        snapshot = await _snapshot(session, user, facts=facts)
    return _PassInput(snapshot=snapshot, read=read)


async def _ask_model(
    settings: Settings, read: _PassInput, *, user_id: UUID, chat_id: UUID, from_history: bool
) -> tuple[MemoryFactUpdateResult | None, ExtractOutcome, bool]:
    """The model's answer, the pass outcome, and whether the cursor may move past these
    lines. A forget the user waits on stops the call (``skipped_lock``): the reply waits on
    the lock this pass holds."""
    finished, result = await unless_user_waits(
        user_id,
        memory_llm.revise_memory_facts(
            settings,
            read.lines,
            existing_facts=read.snapshot.prompt_facts,
            from_history=from_history,
            earlier=read.context,
            # An earlier chat's "next Friday" was said on another day: no date places it.
            today=None if from_history else memory_llm.local_today(read.snapshot.user_timezone),
            week=None if from_history else memory_llm.local_week(read.snapshot.user_timezone),
            forgotten=read.snapshot.forgotten,
        ),
        after_seconds=settings.memory_pass_yield_seconds,
    )
    if not finished:
        return None, "skipped_lock", False
    if result is not None:
        if not from_history:
            await clear_failed_extract_passes(user_id, chat_id)
        return result, None, True
    # Provider error, timeout or unreadable JSON. Keep the cursor so the
    # next turn retries these lines, up to FAILED_PASS_LIMIT times.
    advance = False if from_history else await note_failed_extract_pass(user_id, chat_id)
    logger.warning(
        "memory_extract_model_failed user_id=%s chat_id=%s moving_on=%s",
        user_id,
        chat_id,
        advance,
    )
    return None, "model_failed", advance


async def _stamp(user_id: UUID, chat_id: UUID, cursor: str | None) -> None:
    """Move the chat's live cursor past the lines just read (none for the history scan)."""
    if cursor:
        await stamp_extract_cursor(user_id, chat_id, cursor)
