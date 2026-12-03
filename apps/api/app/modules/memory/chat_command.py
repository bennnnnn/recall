"""A memory command in a chat line, done before the reply so the reply says what happened.

"Forget that I use React" in chat was answered "Done, I've forgotten it" by a prompt note
written before anything was deleted, and under the spend cap the post-turn pass that
deletes never ran (pre-launch review H6). Now the line is applied as the Memory page's
plain-words edit is (``instruct``): the memory model names the facts, the server holds
each name to a saved fact exactly, applies it, and the reply is told only what was
removed. With no model to ask (the spend cap, no key, a failed call) the user's own words
name them (``pass_writes.named_forget_deletes``), so a forget never waits on a budget.

A "remember …" at the active-fact cap is told it can't be saved (``ops.grows_past_cap``).
Best effort: any failure is "unavailable", and the reply says memory couldn't be changed.

The last turn's memory pass may hold the write lock when "forget that" comes (pre-launch
test S7: "remember …", then "forget that" 10-20 s later, and the fact stayed). The line
waits for it (``memory_chat_command_lock_seconds``) while saying so: no background writer
takes the lock meanwhile, and a pass still asking its model gives way after
``memory_pass_yield_seconds`` and writes nothing (``locks``). A forget then stamps the
user's hand edit just before its own line, removed or not: no pass reads a line written
before it again, so the "remember …" line a pass gave way on, or had not read yet, can
never save the fact back, while the forget's own line is still read.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from app.core.config import Settings
from app.core.db import SessionLocal
from app.exceptions import RedisUnavailableError
from app.models.orm import Memory, User
from app.modules.memory import llm as memory_llm
from app.modules.memory import locks
from app.modules.memory import repository as memories_repo
from app.modules.memory.apply import apply_memory_facts
from app.modules.memory.commands import MemoryCommand, forget_requests
from app.modules.memory.fact_quality import memory_command
from app.modules.memory.facts import without_unasked_private
from app.modules.memory.ops import ACTIVE_STATUS, MUTED_STATUS, normalize_memory_text
from app.modules.memory.pass_writes import (
    forget_points_back,
    named_forget_deletes,
    named_mute_ops,
)
from app.modules.memory.schemas import MemoryFactOp
from app.modules.memory.switch import sensitive_memory_on
from app.modules.memory.topics import fact_topic
from app.modules.memory.writes_repository import MemoryFactWrite

logger = logging.getLogger(__name__)

# "removed": the facts went (deleted, or muted for a mute). "nothing": no saved fact is
# what the line names. "unavailable": memory couldn't be changed just now. "full": a
# "remember …" memory has no room for.
ChatMemoryOutcome = Literal["removed", "nothing", "unavailable", "full"]

# How often a chat line tries the lock while another memory write (the last turn's pass)
# holds it, for up to ``memory_chat_command_lock_seconds``.
LOCK_WAIT_SECONDS = 0.25
# The cut-off sits just before the line: a pass reads only lines written after it.
_BEFORE_LINE = timedelta(microseconds=1)


@dataclass(frozen=True)
class ChatMemoryDone:
    """What a chat line's memory command did, for the reply's note."""

    command: Literal["forget", "mute", "keep"]
    outcome: ChatMemoryOutcome
    # The saved facts removed or muted, as they read.
    facts: tuple[str, ...] = ()


async def apply_chat_command(
    settings: Settings,
    user: User,
    line: str,
    *,
    chat_id: UUID,
    earlier: str = "",
    spend_capped: bool = False,
    said_at: datetime | None = None,
    command: MemoryCommand | None = None,
) -> ChatMemoryDone | None:
    """Do what ``line`` tells memory to before the reply; None when it tells it nothing
    this step does (a correction, a plain "remember …" with room: the post-turn pass).
    ``said_at``: when the line was written, the forget's cut-off (now when unknown).
    ``command``: what the line asks, when the turn's read said so (``chat.decision.
    forget_read``); else the rules read it."""
    read_named = command is not None
    command = command or memory_command(line)
    if command == "keep":
        return await _keep(settings, user)
    if command not in ("forget", "mute"):
        return None
    try:
        done = await _remove(
            settings,
            user,
            line,
            command,
            chat_id=chat_id,
            earlier=earlier,
            use_model=not spend_capped,
            cutoff=said_at - _BEFORE_LINE if said_at is not None else None,
        )
    except Exception:
        logger.warning("Chat memory %s failed user_id=%s", command, user.id, exc_info=True)
        return ChatMemoryDone(command=command, outcome="unavailable")
    if command == "forget" and done.outcome != "unavailable":
        # What the line names: its own words ("forget that my laptop wifi keeps dropping"),
        # or the whole line when the turn's read named it. A bare "forget that" or "forget
        # about it" names nothing here (it points back), so no past-chat line goes.
        said = [part for part in forget_requests(line) if len(part.split()) >= _NAMED_WORDS]
        named = said or ([line] if read_named else [])
        if named:
            await forget_said_lines(settings, user.id, " ".join(named))
    return done


# The user's own past-chat lines this close (cosine) to what a forget names say it, and go
# from the recall index. "my laptop wifi keeps dropping" was 0.74 from "my wifi keeps
# dropping on my laptop but my phone is fine", "the thing about my niece doing physics" 0.53
# and 0.54 from her two homework lines, "the cat thing" 0.50 from the cat line; the whole
# line "ok. also forget the thing about my niece doing physics" 0.52 and 0.45; unrelated
# lines of the same chats were 0.31 at most (2026-12-03).
_SAID_LINE_MIN_SIMILARITY = 0.4
# A named part this short ("it") names nothing to look for.
_NAMED_WORDS = 2
# The forget waits this long at most for the embedding, before the reply.
_SAID_LINE_EMBED_SECONDS = 2.0


async def forget_said_lines(settings: Settings, user_id: UUID, named: str) -> None:
    """Drop the user's past-chat lines that say what a forget line names, whether or not a
    saved fact held it. "forget that my laptop wifi keeps dropping" found nothing saved, and
    the next "what do you know about me" read the wifi back from the earlier chat's line
    (live chat, 2026-12-03, daniel#130-#132). The messages stay in their chats. Best effort:
    a failure leaves the lines and the reply as it is."""
    from app.gateways import embedding_gateway
    from app.modules.conversation import history_rag

    if not settings.chat_history_rag_enabled:
        return
    try:
        async with asyncio.timeout(_SAID_LINE_EMBED_SECONDS):
            vector = await embedding_gateway.embed_text(settings, named)
        if not vector:
            return
        async with SessionLocal() as session:
            await history_rag.forget_snippets_near(
                session,
                user_id,
                vector,
                max_distance=1.0 - _SAID_LINE_MIN_SIMILARITY,
                role="user",
            )
            await session.commit()
    except Exception:
        logger.warning("Forget's past-chat lines not dropped user_id=%s", user_id, exc_info=True)


async def _keep(settings: Settings, user: User) -> ChatMemoryDone | None:
    try:
        async with SessionLocal() as session:
            rows = await memories_repo.list_for_user(session, user.id, include_muted=False)
    except Exception:
        logger.info("Memory cap read failed user_id=%s", user.id, exc_info=True)
        return None
    if len(rows) < settings.memory_active_fact_cap:
        return None
    return ChatMemoryDone(command="keep", outcome="full")


async def _remove(
    settings: Settings,
    user: User,
    line: str,
    command: Literal["forget", "mute"],
    *,
    chat_id: UUID,
    earlier: str,
    use_model: bool,
    cutoff: datetime | None,
) -> ChatMemoryDone:
    token = await _lock(user.id, settings.memory_chat_command_lock_seconds)
    if token is None:
        return ChatMemoryDone(command=command, outcome="unavailable")
    keeper = locks.keep_memory_write_lock(user.id, token)
    # A forget reaches a muted fact too: muting kept it saved, and "forget …" deletes it.
    with_muted = command == "forget"
    try:
        async with SessionLocal() as session:
            rows = await memories_repo.list_for_user(session, user.id, include_muted=with_muted)
        saved = {row.id: row.text for row in rows}
        # With Include sensitive topics off, the memory model reads no private fact the
        # user did not ask Recall to keep; the user's own words can still name one.
        shown = rows if sensitive_memory_on(user) else without_unasked_private(rows)
        writes = await _model_writes(settings, line, command, shown, earlier) if use_model else []
        if not writes:
            writes = _named_writes(line, command, saved, chat_id=chat_id, earlier=earlier)
        if writes:
            await apply_memory_facts(
                settings,
                user_id=user.id,
                writes=writes,
                session_factory=SessionLocal,
                memories=memories_repo,
                expected_facts=saved,
                manual_edit=True,
                edited_at=cutoff,
                embed_timeout_seconds=settings.memory_instruct_embed_seconds,
            )
        elif command == "forget":
            # Nothing saved yet: what the line before asked to keep must not be kept now.
            await _stamp_edit(user.id, cutoff)
        if not writes:
            return ChatMemoryDone(command=command, outcome="nothing")
        async with SessionLocal() as session:
            after = await memories_repo.list_for_user(session, user.id, include_muted=with_muted)
    finally:
        locks.stop_keeping(keeper)
        await locks.release_memory_write_lock(user.id, token)
    # A fact still there was not removed: a stale name, or a write the snapshot refused.
    still = {
        row.text
        for row in after
        if row.status == ACTIVE_STATUS or (with_muted and row.status == MUTED_STATUS)
    }
    named = dict.fromkeys(write.match_text or "" for write in writes)
    gone = tuple(text for text in named if text and text not in still)
    return ChatMemoryDone(command=command, outcome="removed" if gone else "nothing", facts=gone)


async def _lock(user_id: UUID, wait_seconds: float) -> str | None:
    """The write lock, waited for while a background pass holds it; None past the wait or
    with Redis down. While it waits it says so, so background writers step aside."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + wait_seconds
    waiting = False
    try:
        while True:
            try:
                token = await locks.take_memory_write_lock(user_id)
            except RedisUnavailableError:
                return None
            if token:
                return token
            if loop.time() >= deadline:
                logger.warning("Chat memory command found memory busy user_id=%s", user_id)
                return None
            # Again each try: another forget that finished may have cleared the mark.
            await locks.note_user_write_waiting(user_id)
            waiting = True
            await asyncio.sleep(LOCK_WAIT_SECONDS)
    finally:
        if waiting:
            await locks.clear_user_write_waiting(user_id)


async def _stamp_edit(user_id: UUID, cutoff: datetime | None) -> None:
    async with SessionLocal() as session:
        await memories_repo.note_manual_edit(session, user_id, at=cutoff)
        await session.commit()


async def _model_writes(
    settings: Settings,
    line: str,
    command: Literal["forget", "mute"],
    rows: list[Memory],
    earlier: str,
) -> list[MemoryFactWrite]:
    """The memory model's removals, each naming a saved fact exactly; none on a failure
    (the user's own words name them then)."""
    try:
        result = await memory_llm.instruct_memory(
            settings,
            line,
            existing_facts=[
                {"type": row.type, "topic": fact_topic(row), "text": row.text} for row in rows
            ],
            earlier=earlier,
            budget_seconds=settings.memory_chat_command_model_seconds,
        )
    except Exception:
        logger.warning("Chat memory model failed; naming by the user's words", exc_info=True)
        return []
    if result is None:
        return []
    op = "delete" if command == "forget" else "mute"
    return removal_writes(result.ops, op, [row.text for row in rows])


def removal_writes(ops: list[MemoryFactOp], op: str, saved: list[str]) -> list[MemoryFactWrite]:
    """The model's ``op`` ops whose ``match_text`` is a saved fact, exactly; the fact's own
    text. Any other op (an add, a guess at a fact that isn't saved) is left out."""
    by_key = {normalize_memory_text(text).casefold(): text for text in saved}
    names = (
        by_key.get(normalize_memory_text(item.match_text or "").casefold())
        for item in ops
        if item.op == op
    )
    return [
        MemoryFactWrite(op=op, type="fact", text="", confidence=1.0, match_text=text)
        for text in dict.fromkeys(name for name in names if name)
    ]


def _named_writes(
    line: str,
    command: Literal["forget", "mute"],
    saved: dict[UUID, str],
    *,
    chat_id: UUID,
    earlier: str,
) -> list[MemoryFactWrite]:
    """The facts the user's own words name ("forget that I use React"), with no model."""
    if command == "mute":
        return named_mute_ops(line, existing_facts=saved, chat_id=chat_id)
    return named_forget_deletes(line, existing_facts=saved, chat_id=chat_id) or (
        forget_points_back(line, earlier, saved, chat_id)
    )
