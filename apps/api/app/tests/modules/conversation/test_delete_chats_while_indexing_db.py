"""PostgreSQL, two connections: chats deleted while an index job replaces their message's chunks.

The job held the chunks and wanted the message; the delete held the message and wanted the chunks:
a deadlock, and "delete all chats" answered 500 (2026-12-28). The user's row orders the two.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import SessionLocal, engine
from app.models.orm import Chat, Message, MessageChunk, User
from app.modules.account import lifecycle as account_lifecycle
from app.modules.chat import service
from app.modules.conversation import chats_repository, chunks_repository
from app.repositories import users as users_repo

_Delete = Callable[[AsyncSession, User, Message], Awaitable[object]]


async def _all(session: AsyncSession, user: User, _message: Message) -> object:
    return await service.delete_all_chats(session, user, settings=Settings())


async def _one(session: AsyncSession, user: User, message: Message) -> object:
    await service.delete_chat(session, user, message.chat_id, settings=Settings())
    return None


async def _chosen(session: AsyncSession, user: User, message: Message) -> object:
    return await service.bulk_chats(session, user, action="delete", chat_ids=[message.chat_id])


async def _index(session: AsyncSession, message: Message) -> None:
    await chunks_repository.replace_chunks_of_messages(
        session,
        user_id=message.user_id,
        messages=[(message.id, message.chat_id, "user", [(0, "a line", None)])],
    )


@pytest.fixture
async def said() -> AsyncIterator[tuple[User, Message]]:
    """A committed line, its chunk stored; erased afterwards."""
    await engine.dispose(close=False)
    async with SessionLocal() as session:
        user = User(email=f"{uuid4()}@example.com", name="Deletes", google_sub=str(uuid4()))
        session.add(user)
        await session.flush()
        chat = await chats_repository.create(session, user_id=user.id, model="free-chat")
        message = Message(chat_id=chat.id, user_id=user.id, role="user", content="a line")
        session.add(message)
        await session.flush()
        await _index(session, message)
        await session.commit()
        user_id = user.id
    try:
        yield user, message
    finally:
        async with SessionLocal() as session:
            await account_lifecycle.erase_user_rows(session, user_id)
        await engine.dispose(close=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("remove", [_all, _one, _chosen])
async def test_a_delete_waits_for_the_index_job(said: tuple[User, Message], remove: _Delete):
    user, message = said

    async def remove_them() -> None:
        async with SessionLocal() as session:
            await remove(session, user, message)

    async with SessionLocal() as job:
        await users_repo.lock_for_child_rows(job, user.id)
        await job.execute(delete(MessageChunk).where(MessageChunk.message_id == message.id))
        removing = asyncio.create_task(remove_them())
        await asyncio.sleep(0.3)
        assert not removing.done()
        await _index(job, message)
        await job.commit()
    await asyncio.wait_for(removing, timeout=10)
    async with SessionLocal() as session:
        for table in (Chat, Message, MessageChunk):
            rows = select(func.count()).select_from(table).where(table.user_id == user.id)
            assert await session.scalar(rows) == 0
