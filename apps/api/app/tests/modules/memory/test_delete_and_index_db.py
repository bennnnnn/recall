"""PostgreSQL, two connections: a fact deleted by hand while an index job stores its line.

The job embedded the line before the delete dropped its snippets, and stored it after
(review of #3229). The user's row orders the two, and the job reads the delete's time once it
holds it.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.db import SessionLocal, engine
from app.models.orm import Memory, Message, MessageChunk, User
from app.modules.account import lifecycle as account_lifecycle
from app.modules.conversation import chats_repository, history_rag
from app.modules.memory import crud
from app.modules.memory import repository as memories_repo
from app.modules.memory.writes_repository import MemoryFactWrite, apply_fact_ops

SAID = "I have asthma, can I still run a marathon?"


class _Line(NamedTuple):
    user_id: UUID
    message: Message
    fact_id: UUID


@pytest.fixture
async def line(fake_redis: Any) -> AsyncIterator[_Line]:
    """A committed line with the fact read from it; erased afterwards."""
    await engine.dispose(close=False)
    async with SessionLocal() as session:
        user = User(email=f"{uuid4()}@example.com", name="Asthma", google_sub=str(uuid4()))
        session.add(user)
        await session.flush()
        chat = await chats_repository.create(session, user_id=user.id, model="free-chat")
        said_at = datetime.now(UTC) - timedelta(minutes=1)
        message = Message(
            chat_id=chat.id, user_id=user.id, role="user", content=SAID, created_at=said_at
        )
        session.add(message)
        await session.flush()
        fact = Memory(
            user_id=user.id,
            type="fact",
            topic="notes",
            text="User has asthma",
            confidence=1.0,
            source_message_id=message.id,
            source_quote="I have asthma",
        )
        session.add(fact)
        await session.commit()
        made = _Line(user.id, message, fact.id)
    try:
        yield made
    finally:
        async with SessionLocal() as session:
            await account_lifecycle.erase_user_rows(session, made.user_id)
        await engine.dispose(close=False)


async def _index(line: _Line) -> int:
    message = line.message
    chunks: list[tuple[int, str, list[float] | None]] = [(0, f"User: {SAID}", [0.5] * 1536)]
    rows = [(message.id, message.chat_id, "user", chunks)]
    said_at = {message.id: message.created_at}
    return await history_rag._store(Settings(), line.user_id, rows, said_at)


async def _snippets(user_id: UUID) -> list[str]:
    async with SessionLocal() as session:
        found = await session.scalars(
            select(MessageChunk.text).where(MessageChunk.user_id == user_id)
        )
        return list(found)


@pytest.mark.asyncio
async def test_a_store_that_meets_the_delete_waits_and_leaves_the_line_out(line: _Line) -> None:
    async with SessionLocal() as deleting:
        assert await memories_repo.delete_by_id(deleting, line.user_id, line.fact_id, commit=False)
        storing = asyncio.create_task(_index(line))
        await asyncio.sleep(0.3)
        assert not storing.done()
        await deleting.commit()
    assert await asyncio.wait_for(storing, 5.0) == 0
    assert await _snippets(line.user_id) == []


@pytest.mark.asyncio
async def test_a_delete_after_the_store_drops_the_line(line: _Line) -> None:
    assert await _index(line) == 1
    async with SessionLocal() as session:
        assert await crud.delete_memory(session, line.user_id, line.fact_id)
    assert await _snippets(line.user_id) == []
    # And a job retried after it does not put it back.
    assert await _index(line) == 0


@pytest.mark.asyncio
async def test_a_delete_that_removes_nothing_moves_no_time(line: _Line) -> None:
    async with SessionLocal() as session:
        assert not await crud.delete_memory(session, line.user_id, uuid4())
        assert not await crud.delete_memory_document(session, line.user_id, "goals")
    assert await history_rag.last_forget(line.user_id) is None
    assert await _index(line) == 1


@pytest.mark.asyncio
async def test_clear_all_moves_it(line: _Line) -> None:
    async with SessionLocal() as session:
        assert await crud.delete_all_memories(session, line.user_id) == 1
    assert await _index(line) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("asked", [True, False])
async def test_a_forget_in_words_moves_it_and_the_models_own_cleanup_does_not(
    line: _Line, asked: bool
) -> None:
    """ "I don't have asthma anymore" on the Memory page: no word of it names a removal."""
    write = MemoryFactWrite(
        op="delete", type="fact", text="", confidence=1.0, match_text="User has asthma"
    )
    async with SessionLocal() as session:
        await apply_fact_ops(
            session, line.user_id, [write], None, active_cap=150, purge_history=asked
        )
        await session.commit()
    assert await _index(line) == (0 if asked else 1)
