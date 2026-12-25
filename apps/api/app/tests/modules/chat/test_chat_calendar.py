"""``GET /chats/calendar``: the chats the user wrote in on each day of a month.

The drawer files a chat under its last day only. The calendar has it there and, going by the
messages, under each day before: one come back to weeks later is still under the day it began.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.orm import Chat, Message, User
from app.modules.chat import api as chats_api
from app.modules.conversation import chats_repository as chats_repo
from app.repositories import users as users_repo


async def _user(session: AsyncSession) -> User:
    return await users_repo.create(
        session,
        email=f"{uuid4()}@example.com",
        name="Looks Back",
        avatar_url=None,
        google_sub=str(uuid4()),
    )


@pytest.fixture
async def user(db_session: AsyncSession) -> User:
    return await _user(db_session)


@pytest.fixture
async def client(db_session: AsyncSession, user: User) -> AsyncIterator[httpx.AsyncClient]:
    app = FastAPI()
    app.include_router(chats_api.router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db_session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


async def _chat(
    session: AsyncSession, user: User, *sent: datetime, replied: datetime | None = None
) -> Chat:
    chat = await chats_repo.create(session, user_id=user.id, model="free-chat")
    said = [("user", at) for at in sent] + ([("assistant", replied)] if replied else [])
    for role, at in said:
        session.add(
            Message(chat_id=chat.id, user_id=user.id, role=role, content="hi", created_at=at)
        )
    await session.execute(update(Chat).where(Chat.id == chat.id).values(updated_at=max(sent)))
    await session.commit()
    return chat


async def _days(
    client: httpx.AsyncClient, month: str, zone: str | None = "UTC"
) -> dict[str, list[str]]:
    params = {"month": month} | ({"client_timezone": zone} if zone else {})
    response = await client.get("/chats/calendar", params=params)
    assert response.status_code == 200, response.text
    return {day: [chat["id"] for chat in chats] for day, chats in response.json()["days"].items()}


@pytest.mark.asyncio
async def test_a_chat_is_under_every_day_the_user_wrote_in_it(
    client: httpx.AsyncClient, db_session: AsyncSession, user: User
) -> None:
    returned_to = await _chat(
        db_session,
        user,
        datetime(2026, 10, 12, 9, tzinfo=UTC),
        datetime(2026, 10, 12, 10, tzinfo=UTC),
        datetime(2026, 12, 3, 9, tzinfo=UTC),
    )
    later_that_day = await _chat(db_session, user, datetime(2026, 10, 12, 20, tzinfo=UTC))

    # Begun first that day and written in last: it is the newest of the day.
    first_and_last = await _chat(
        db_session,
        user,
        datetime(2026, 10, 12, 8, tzinfo=UTC),
        datetime(2026, 10, 12, 21, tzinfo=UTC),
    )

    october = await _days(client, "2026-10")
    in_order = [str(chat.id) for chat in (first_and_last, later_that_day, returned_to)]
    assert october == {"2026-10-12": in_order}
    assert await _days(client, "2026-12") == {"2026-12-03": [str(returned_to.id)]}
    assert await _days(client, "2026-11") == {}


@pytest.mark.asyncio
async def test_the_days_and_the_months_edges_are_the_phones(
    client: httpx.AsyncClient, db_session: AsyncSession, user: User
) -> None:
    # 00:05 on 1 November in Kathmandu, still 31 October in UTC.
    chat = await _chat(db_session, user, datetime(2026, 10, 31, 18, 20, tzinfo=UTC))
    assert await _days(client, "2026-11", "Asia/Kathmandu") == {"2026-11-01": [str(chat.id)]}
    assert await _days(client, "2026-10", "Asia/Kathmandu") == {}
    assert await _days(client, "2026-10") == {"2026-10-31": [str(chat.id)]}
    # The profile's zone when the phone names none it knows.
    user.timezone = "Asia/Kathmandu"
    assert await _days(client, "2026-11", "Not/AZone") == {"2026-11-01": [str(chat.id)]}


@pytest.mark.asyncio
async def test_december_ends_with_the_year(
    client: httpx.AsyncClient, db_session: AsyncSession, user: User
) -> None:
    last = await _chat(db_session, user, datetime(2026, 12, 31, 23, 59, tzinfo=UTC))
    await _chat(db_session, user, datetime(2027, 1, 1, 0, 0, tzinfo=UTC))
    assert await _days(client, "2026-12") == {"2026-12-31": [str(last.id)]}


@pytest.mark.asyncio
async def test_archived_chats_other_peoples_and_empty_ones_are_left_out(
    client: httpx.AsyncClient, db_session: AsyncSession, user: User
) -> None:
    at = datetime(2026, 10, 12, 9, tzinfo=UTC)
    archived = await _chat(db_session, user, at)
    await chats_repo.set_archived(db_session, archived, True)
    await _chat(db_session, await _user(db_session), at)
    empty = await chats_repo.create(db_session, user_id=user.id, model="free-chat")
    await db_session.execute(update(Chat).where(Chat.id == empty.id).values(updated_at=at))
    assert await _days(client, "2026-10") == {}


@pytest.mark.asyncio
async def test_a_chat_is_on_the_day_the_drawer_files_it_under(
    client: httpx.AsyncClient, db_session: AsyncSession, user: User
) -> None:
    """Written in October, its last reply regenerated in December: the drawer's December
    heading lists it, so December's calendar does."""
    chat = await _chat(db_session, user, datetime(2026, 10, 20, 9, tzinfo=UTC))
    december = datetime(2026, 12, 3, 9, tzinfo=UTC)
    await db_session.execute(update(Chat).where(Chat.id == chat.id).values(updated_at=december))
    assert await _days(client, "2026-12") == {"2026-12-03": [str(chat.id)]}
    assert await _days(client, "2026-10") == {"2026-10-20": [str(chat.id)]}


@pytest.mark.asyncio
async def test_a_day_of_a_reply_alone_is_not_the_users(
    client: httpx.AsyncClient, db_session: AsyncSession, user: User
) -> None:
    first, regenerated, last = (datetime(2026, 12, day, 9, tzinfo=UTC) for day in (1, 3, 5))
    chat = await _chat(db_session, user, first, last, replied=regenerated)
    assert await _days(client, "2026-12") == {
        "2026-12-05": [str(chat.id)],
        "2026-12-01": [str(chat.id)],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("month", ["", "2026-13", "2026-00", "0000-01", "2026-1", "2026-10-12"])
async def test_a_month_that_is_none_is_refused(client: httpx.AsyncClient, month: str) -> None:
    response = await client.get("/chats/calendar", params={"month": month})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_a_message_stopped_before_its_reply_still_marks_its_day(
    client: httpx.AsyncClient, db_session: AsyncSession, user: User
) -> None:
    # Only a saved reply moves ``updated_at``: it is still October's.
    october = datetime(2026, 10, 30, 9, tzinfo=UTC)
    chat = await _chat(db_session, user, october, datetime(2026, 11, 3, 9, tzinfo=UTC))
    await db_session.execute(update(Chat).where(Chat.id == chat.id).values(updated_at=october))
    await db_session.commit()
    assert await _days(client, "2026-11") == {"2026-11-03": [str(chat.id)]}


@pytest.mark.asyncio
async def test_a_month_past_the_most_it_holds_drops_whole_days(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    user: User,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(chats_repo, "_MONTH_CHAT_DAYS_MAX", 2)
    older = [
        await _chat(db_session, user, datetime(2026, 10, 5, hour, tzinfo=UTC)) for hour in (8, 9)
    ]
    assert len((await _days(client, "2026-10"))["2026-10-05"]) == 2
    newest = await _chat(db_session, user, datetime(2026, 10, 12, 9, tzinfo=UTC))
    assert older and await _days(client, "2026-10") == {"2026-10-12": [str(newest.id)]}
    # One day alone past it keeps its newest chats: an empty month would say none.
    await chats_repo.delete_many(db_session, user.id, [newest.id])
    third = await _chat(db_session, user, datetime(2026, 10, 5, 10, tzinfo=UTC))
    assert await _days(client, "2026-10") == {"2026-10-05": [str(third.id), str(older[1].id)]}


@pytest.mark.asyncio
async def test_a_pinned_chat_is_only_on_the_days_written_in(
    client: httpx.AsyncClient, db_session: AsyncSession, user: User
) -> None:
    """The drawer lists it under Pinned, never under a month."""
    chat = await _chat(db_session, user, datetime(2026, 10, 20, 9, tzinfo=UTC))
    december = datetime(2026, 12, 3, 9, tzinfo=UTC)
    await db_session.execute(
        update(Chat).where(Chat.id == chat.id).values(updated_at=december, pinned=True)
    )
    assert await _days(client, "2026-12") == {}
    assert await _days(client, "2026-10") == {"2026-10-20": [str(chat.id)]}


@pytest.mark.asyncio
async def test_a_zones_summer_time_is_the_days_too(
    client: httpx.AsyncClient, db_session: AsyncSession, user: User
) -> None:
    # 00:30 on 1 July in summer time; Postgres reads "CET" as a fixed +01:00, still 30 June.
    chat = await _chat(db_session, user, datetime(2026, 6, 30, 22, 30, tzinfo=UTC))
    assert await _days(client, "2026-07", "CET") == {"2026-07-01": [str(chat.id)]}
    assert await _days(client, "2026-06", "CET") == {}
    # The clocks go back on 25 October: the day after starts an hour later in UTC.
    late = await _chat(db_session, user, datetime(2026, 10, 25, 22, 30, tzinfo=UTC))
    assert await _days(client, "2026-10", "CET") == {"2026-10-25": [str(late.id)]}
