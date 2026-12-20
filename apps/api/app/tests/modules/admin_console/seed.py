"""Rows for the admin's tests, dated 2001 so the development database's own rows, which
the tests share, fall outside every window they read."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Chat, ChatShare, Message, UsageDaily, User

TODAY = date(2001, 3, 5)
# What a user wrote: no page may show it.
SECRET = "my-landlord-is-ernesto-42"


def at(day: date, hour: int = 12) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC)


@dataclass(frozen=True)
class Seeded:
    pro_id: UUID
    pro_email: str
    free_id: UUID
    share_id: str


async def seed(session: AsyncSession) -> Seeded:
    """A Pro account on trial that signed up today, chatted today and yesterday and shared a
    chat, and a Free one that signed up yesterday and spent less."""
    tag = uuid4().hex[:10]
    pro = User(
        email=f"Admin-Pro-{tag}@Example.com",
        plan="pro",
        plan_trial=True,
        # Newest of any period, so the Pro list's first row.
        plan_period_started_at=datetime(2099, 1, 1, tzinfo=UTC),
        created_at=at(TODAY, 1),
    )
    free = User(email=f"admin-free-{tag}@example.com", created_at=at(TODAY - timedelta(days=1)))
    session.add_all([pro, free])
    await session.flush()
    chat = Chat(user_id=pro.id, title="Rent letter")
    free_chat = Chat(user_id=free.id, title="Homework")
    session.add_all([chat, free_chat])
    await session.flush()
    session.add_all(
        [
            Message(
                chat_id=chat.id,
                user_id=pro.id,
                role="user",
                content=SECRET,
                created_at=at(TODAY, 9),
            ),
            Message(
                chat_id=chat.id,
                user_id=pro.id,
                role="assistant",
                content=SECRET,
                created_at=at(TODAY, 9),
            ),
            Message(
                chat_id=chat.id,
                user_id=pro.id,
                role="user",
                content=SECRET,
                created_at=at(TODAY, 10),
            ),
            Message(
                chat_id=chat.id,
                user_id=pro.id,
                role="user",
                content=SECRET,
                created_at=at(TODAY - timedelta(days=1)),
            ),
            Message(
                chat_id=free_chat.id,
                user_id=free.id,
                role="user",
                content=SECRET,
                created_at=at(TODAY - timedelta(days=1)),
            ),
            # Before the window: counted nowhere.
            Message(
                chat_id=chat.id,
                user_id=pro.id,
                role="user",
                content=SECRET,
                created_at=at(TODAY - timedelta(days=14)),
            ),
            UsageDaily(
                user_id=pro.id,
                date=TODAY,
                input_tokens=300,
                output_tokens=200,
                est_cost_usd=Decimal("0.5"),
            ),
            UsageDaily(
                user_id=pro.id,
                date=TODAY - timedelta(days=1),
                input_tokens=100,
                output_tokens=0,
                est_cost_usd=Decimal("0.25"),
            ),
            UsageDaily(
                user_id=free.id,
                date=TODAY - timedelta(days=1),
                input_tokens=50,
                output_tokens=50,
                est_cost_usd=Decimal("0.125"),
            ),
            # Last month: in the window's total, not in this month's.
            UsageDaily(
                user_id=pro.id,
                date=TODAY.replace(day=1) - timedelta(days=1),
                input_tokens=1,
                output_tokens=1,
                est_cost_usd=Decimal("2"),
            ),
        ]
    )
    share = ChatShare(
        id=secrets.token_urlsafe(16),
        user_id=pro.id,
        chat_id=chat.id,
        title="Rent letter",
        messages=[{"role": "user", "content": SECRET}],
    )
    session.add(share)
    await session.flush()
    return Seeded(pro.id, pro.email, free.id, share.id)
