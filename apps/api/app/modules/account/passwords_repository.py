"""The rows of ``user_passwords``. Nothing here commits: the caller owns the transaction."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import UserPassword


async def get(session: AsyncSession, user_id: UUID) -> UserPassword | None:
    return await session.get(UserPassword, user_id)


async def get_locked(session: AsyncSession, user_id: UUID) -> UserPassword | None:
    """The password, which nobody replaces or drops until the caller's transaction ends."""
    return await session.get(UserPassword, user_id, with_for_update=True)


async def save(
    session: AsyncSession, user_id: UUID, password_hash: str, *, email_proven_at: datetime | None
) -> None:
    """Set the account's password, in place of any it had."""
    values = {"password_hash": password_hash, "email_proven_at": email_proven_at}
    await session.execute(
        insert(UserPassword)
        .values(user_id=user_id, **values)
        .on_conflict_do_update(index_elements=[UserPassword.user_id], set_=values)
    )


async def delete_unproven(session: AsyncSession, user_id: UUID) -> bool:
    """Drop a password no emailed code ever set; whether there was one."""
    dropped = await session.execute(
        delete(UserPassword)
        .where(UserPassword.user_id == user_id, UserPassword.email_proven_at.is_(None))
        .returning(UserPassword.user_id)
    )
    return dropped.first() is not None
