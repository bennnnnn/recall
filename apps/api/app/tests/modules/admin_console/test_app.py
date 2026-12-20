"""The admin's pages over the test database: what they show, what they never show, and the
one write, offered only with a write URL and taken only from its own confirmed form."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast
from unittest.mock import AsyncMock, MagicMock, patch

import fakeredis.aioredis
from httpx import ASGITransport, AsyncClient
from redis import exceptions as redis_errors
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import jobs
from app.models.orm import ChatShare
from app.modules.admin_console.app import build_app
from app.modules.admin_console.database import SessionOpener, Sources
from app.modules.sharing import service as sharing_service

from .seed import SECRET, TODAY, seed

_MARKUP = '<b onclick="x()">Rent</b>'


def _opener(session: AsyncSession) -> SessionOpener:
    @asynccontextmanager
    async def opened() -> AsyncIterator[AsyncSession]:
        yield session

    return opened


async def _closed() -> None:
    return None


def _client(
    session: AsyncSession,
    *,
    writes: bool,
    redis: Redis | None = None,
    host: str = "127.0.0.1:8077",
) -> AsyncClient:
    sources = Sources(
        read=_opener(session),
        write=_opener(session) if writes else None,
        redis=redis,
        close=_closed,
    )
    return AsyncClient(transport=ASGITransport(app=build_app(sources)), base_url=f"http://{host}")


def _csrf(page: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', page)
    assert match is not None
    return match.group(1)


async def test_the_overview_shows_the_days_spenders_plans_and_failed_jobs(
    db_session: AsyncSession, fake_redis: fakeredis.aioredis.FakeRedis
) -> None:
    seeded = await seed(db_session)
    await fake_redis.xadd(
        jobs.JOBS_DLQ_STREAM,
        {
            "type": "memory",
            "payload": f'{{"text": "{SECRET}"}}',
            "error": "delivered 6 times without finishing",
            "failed_at": "2001-03-05T10:00:00+00:00",
        },
    )

    with patch("app.modules.admin_console.app.utc_today", return_value=TODAY):
        async with _client(db_session, writes=False, redis=fake_redis) as client:
            page = await client.get("/")

    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert "<td>2001-03-05</td>" in page.text
    assert "$0.5000" in page.text and "$2.7500" in page.text
    assert seeded.pro_email in page.text
    assert "<td>memory</td>" in page.text and "delivered 6 times" in page.text
    # The hourly pass never replays a memory job: the owner has to.
    assert "<td>replay by hand</td>" in page.text and "replays hourly" not in page.text
    assert SECRET not in page.text


async def test_without_a_redis_url_the_failed_jobs_say_how_to_see_them(
    db_session: AsyncSession,
) -> None:
    async with _client(db_session, writes=False) as client:
        page = await client.get("/")

    assert "Set ADMIN_REDIS_URL" in page.text


async def test_a_redis_that_does_not_answer_leaves_the_rest_of_the_overview(
    db_session: AsyncSession,
) -> None:
    broken = MagicMock()
    broken.xrevrange = AsyncMock(side_effect=redis_errors.ConnectionError("refused"))

    async with _client(db_session, writes=False, redis=cast(Redis, broken)) as client:
        page = await client.get("/")

    assert page.status_code == 200
    assert "Could not read them (ConnectionError)" in page.text
    assert "Top spenders today" in page.text


async def test_an_account_lookup_shows_plan_usage_and_links_never_messages(
    db_session: AsyncSession,
) -> None:
    seeded = await seed(db_session)

    with patch("app.modules.admin_console.app.utc_today", return_value=TODAY):
        async with _client(db_session, writes=False) as client:
            found = await client.get("/account", params={"q": seeded.pro_email.lower()})
            missing = await client.get("/account", params={"q": "nobody-admin@example.com"})
            blank = await client.get("/account")

    assert str(seeded.pro_id) in found.text
    assert "pro (trial)" in found.text
    assert "<td>2</td>" in found.text  # messages sent today
    assert "$0.7500" in found.text  # this month
    assert seeded.share_id in found.text and "Rent letter" in found.text
    assert SECRET not in found.text
    assert "No account has that email or id." in missing.text
    assert blank.status_code == 200 and "No account" not in blank.text


async def test_without_a_write_url_no_delete_is_offered_or_taken(
    db_session: AsyncSession,
) -> None:
    seeded = await seed(db_session)

    async with _client(db_session, writes=False) as client:
        page = await client.get(
            "/link", params={"id": f"https://getraylem.com/s/{seeded.share_id}"}
        )
        posted = await client.post(
            "/link/delete", data={"share_id": seeded.share_id, "csrf": "x", "confirm": "yes"}
        )

    assert "Rent letter" in page.text and seeded.pro_email in page.text
    assert "Delete link" not in page.text and 'name="csrf"' not in page.text
    assert "Set ADMIN_WRITE_DATABASE_URL" in page.text
    assert SECRET not in page.text
    assert posted.status_code == 404
    assert await sharing_service.public_share(db_session, seeded.share_id) is not None


async def test_the_delete_needs_its_forms_token_and_the_confirm(db_session: AsyncSession) -> None:
    seeded = await seed(db_session)

    async with _client(db_session, writes=True) as client:
        page = await client.get("/link", params={"id": seeded.share_id})
        token = _csrf(page.text)
        forged = await client.post(
            "/link/delete", data={"share_id": seeded.share_id, "csrf": "forged", "confirm": "yes"}
        )
        not_ascii = await client.post(
            "/link/delete", data={"share_id": seeded.share_id, "csrf": "é", "confirm": "yes"}
        )
        unconfirmed = await client.post(
            "/link/delete", data={"share_id": seeded.share_id, "csrf": token}
        )
        bad_id = await client.post(
            "/link/delete", data={"share_id": "../x", "csrf": token, "confirm": "yes"}
        )

    assert "Delete link" in page.text
    assert forged.status_code == not_ascii.status_code == 403
    assert unconfirmed.status_code == bad_id.status_code == 400
    assert await sharing_service.public_share(db_session, seeded.share_id) is not None


async def test_a_confirmed_delete_removes_the_link_through_sharing(
    db_session: AsyncSession,
) -> None:
    seeded = await seed(db_session)

    async with _client(db_session, writes=True) as client:
        token = _csrf((await client.get("/link", params={"id": seeded.share_id})).text)
        with patch.object(
            sharing_service, "delete_share", wraps=sharing_service.delete_share
        ) as delete_share:
            done = await client.post(
                "/link/delete",
                data={"share_id": seeded.share_id, "csrf": token, "confirm": "yes"},
            )
        again = await client.post(
            "/link/delete", data={"share_id": seeded.share_id, "csrf": token, "confirm": "yes"}
        )

    assert done.status_code == 200 and "Deleted." in done.text
    delete_share.assert_awaited_once()
    assert await sharing_service.public_share(db_session, seeded.share_id) is None
    assert "already gone" in again.text


async def test_a_page_reached_by_another_host_name_is_refused(db_session: AsyncSession) -> None:
    async with _client(db_session, writes=True, host="attacker.example:8077") as client:
        page = await client.get("/")

    assert page.status_code == 400


async def test_a_title_with_markup_is_shown_as_text(db_session: AsyncSession) -> None:
    seeded = await seed(db_session)
    share = await db_session.get(ChatShare, seeded.share_id)
    assert share is not None
    share.title = _MARKUP
    await db_session.flush()

    async with _client(db_session, writes=False) as client:
        on_account = await client.get("/account", params={"q": str(seeded.pro_id)})
        on_link = await client.get("/link", params={"id": seeded.share_id})

    for page in (on_account, on_link):
        assert _MARKUP not in page.text
        assert "&lt;b onclick=&quot;x()&quot;&gt;Rent&lt;/b&gt;" in page.text


async def test_a_lookup_echoes_its_query_as_text(db_session: AsyncSession) -> None:
    async with _client(db_session, writes=False) as client:
        page = await client.get("/account", params={"q": '"><script>x()</script>'})

    assert "<script>" not in page.text
    assert "&quot;&gt;&lt;script&gt;" in page.text
