"""Shared links' rows. Writes take ``commit``; with ``commit=False`` the caller owns the
transaction (CLAUDE.md, Transaction ownership)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, NamedTuple, cast
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sharing.models import ChatShare


class ShareRow(NamedTuple):
    """A link as Settings lists it: no copy of the chat."""

    id: str
    chat_id: UUID
    title: str | None
    created_at: datetime


async def add(session: AsyncSession, share: ChatShare, *, commit: bool = True) -> ChatShare:
    session.add(share)
    if commit:
        await session.commit()
        await session.refresh(share)
    else:
        await session.flush()
    return share


async def count_for_user(session: AsyncSession, user_id: UUID) -> int:
    result = await session.execute(
        select(func.count()).select_from(ChatShare).where(ChatShare.user_id == user_id)
    )
    return int(result.scalar_one())


async def list_for_user(session: AsyncSession, user_id: UUID, *, limit: int) -> list[ShareRow]:
    """The user's links, newest first."""
    result = await session.execute(
        select(ChatShare.id, ChatShare.chat_id, ChatShare.title, ChatShare.created_at)
        .where(ChatShare.user_id == user_id)
        .order_by(ChatShare.created_at.desc(), ChatShare.id.desc())
        .limit(limit)
    )
    return [ShareRow(*row) for row in result.all()]


async def list_copies_for_user(
    session: AsyncSession, user_id: UUID, *, limit: int
) -> list[ChatShare]:
    """The user's links with their copies of the chat, newest first (the data export)."""
    result = await session.execute(
        select(ChatShare)
        .where(ChatShare.user_id == user_id)
        .order_by(ChatShare.created_at.desc(), ChatShare.id.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def get(session: AsyncSession, share_id: str) -> ChatShare | None:
    return await session.get(ChatShare, share_id)


async def delete_one(
    session: AsyncSession, user_id: UUID, share_id: str, *, commit: bool = True
) -> bool:
    """Deletes the user's link; False when it is not theirs or is gone."""
    result = cast(
        CursorResult[Any],
        await session.execute(
            delete(ChatShare).where(ChatShare.id == share_id, ChatShare.user_id == user_id)
        ),
    )
    if commit:
        await session.commit()
    return int(result.rowcount or 0) > 0


async def delete_all_for_user(session: AsyncSession, user_id: UUID, *, commit: bool = True) -> None:
    await session.execute(delete(ChatShare).where(ChatShare.user_id == user_id))
    if commit:
        await session.commit()
