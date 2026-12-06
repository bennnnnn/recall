"""Shared links: only the chat's owner makes, lists and deletes them; anyone holding one
reads its copy, and nothing of the account beyond it. Deleting the chat or the account
deletes its links."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models.orm import ChatShare, Message, User

from .conftest import World


async def _share(world: World, chat_id: UUID | None = None) -> dict[str, Any]:
    chat = chat_id or world.a_data.chat_id
    response = await world.client.post(f"/chats/{chat}/share", headers=world.a.headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def _share_count(chat_id: UUID) -> int:
    async with SessionLocal() as session:
        result = await session.execute(
            select(func.count()).select_from(ChatShare).where(ChatShare.chat_id == chat_id)
        )
        return int(result.scalar_one())


def _flag(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_share_creates_a_link_to_the_chat_as_it_is_now(world: World) -> None:
    c, a, data = world.client, world.a, world.a_data
    share = await _share(world)

    assert share["url"] == f"http://test/s/{share['id']}"
    assert len(share["id"]) >= 22 and str(data.chat_id) not in share["url"]
    assert share["chat_id"] == str(data.chat_id)

    async with SessionLocal() as session:
        session.add(
            Message(chat_id=data.chat_id, user_id=a.id, role="user", content="later message")
        )
        await session.commit()

    public = await c.get(f"/shares/{share['id']}")
    assert public.status_code == 200
    assert public.headers["cache-control"] == "no-store"
    body = public.json()
    assert body["title"] == f"A private {data.secret_word}"
    assert [m["role"] for m in body["messages"]] == ["user", "assistant"]
    assert "later message" not in public.text
    # Nothing of the account rides along: no id, name, email, memory or to-dos.
    async with SessionLocal() as session:
        owner = await session.get(User, a.id)
        assert owner is not None
        email = owner.email
    for private in (str(a.id), "Owner A", email, "User is planning", f"buy {data.secret_word}"):
        assert private not in public.text


@pytest.mark.asyncio
async def test_only_the_owner_can_share_list_or_delete(world: World) -> None:
    c, a, b, data = world.client, world.a, world.b, world.a_data
    share = await _share(world)

    refused = await c.post(f"/chats/{data.chat_id}/share", headers=b.headers)
    missing = await c.post(f"/chats/{uuid4()}/share", headers=b.headers)
    assert refused.status_code == missing.status_code == 404
    assert refused.json() == missing.json()
    assert (await c.post(f"/chats/{data.chat_id}/share")).status_code in (401, 403)

    assert (await c.get("/chats/shares", headers=b.headers)).json() == {"shares": []}
    gone = await c.delete(f"/chats/shares/{share['id']}", headers=b.headers)
    assert gone.status_code == 404
    await c.request("DELETE", "/chats/shares", json={"confirm": "delete"}, headers=b.headers)
    assert await _share_count(data.chat_id) == 1

    listed = (await c.get("/chats/shares", headers=a.headers)).json()["shares"]
    assert [row["id"] for row in listed] == [share["id"]]
    assert (await c.delete(f"/chats/shares/{share['id']}", headers=a.headers)).status_code == 204
    assert (await c.get(f"/shares/{share['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_delete_all_links_needs_its_confirmation(world: World) -> None:
    c, a, data = world.client, world.a, world.a_data
    await _share(world)
    await _share(world)

    unconfirmed = await c.request("DELETE", "/chats/shares", headers=a.headers)
    assert unconfirmed.status_code == 400
    assert unconfirmed.json()["detail"]["code"] == "confirm_required"
    assert await _share_count(data.chat_id) == 2

    confirmed = await c.request(
        "DELETE", "/chats/shares", json={"confirm": "delete"}, headers=a.headers
    )
    assert confirmed.status_code == 204
    assert await _share_count(data.chat_id) == 0


@pytest.mark.asyncio
async def test_deleting_the_chat_deletes_its_links(world: World) -> None:
    c, a, data = world.client, world.a, world.a_data
    share = await _share(world)

    assert (await c.delete(f"/chats/{data.chat_id}", headers=a.headers)).status_code == 204

    assert await _share_count(data.chat_id) == 0
    assert (await c.get(f"/s/{share['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_export_lists_the_users_links(world: World) -> None:
    c, a = world.client, world.a
    share = await _share(world)

    exported = (await c.get("/auth/me/export", headers=a.headers)).json()

    [link] = exported["shared_links"]
    assert link["url"].endswith(f"/s/{share['id']}")
    assert link["chat_id"] == share["chat_id"]
    # The link's own copy: it keeps what a regenerate or a delete later takes off the chat.
    public = (await c.get(f"/shares/{share['id']}")).json()
    assert link["messages"] == public["messages"]
    assert link["locale"] == public["locale"]


@pytest.mark.asyncio
async def test_page_is_the_escaped_copy_with_a_strict_policy(world: World) -> None:
    c, a, data = world.client, world.a, world.a_data
    async with SessionLocal() as session:
        session.add(
            Message(
                chat_id=data.chat_id,
                user_id=a.id,
                role="assistant",
                content="<script>alert(1)</script> **bold** $x^2$",
            )
        )
        await session.commit()
    share = await _share(world)

    page = await c.get(f"/s/{share['id']}", headers={"User-Agent": "iPhone"})

    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert page.headers["x-robots-tag"] == "noindex, nofollow"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in page.headers["content-security-policy"]
    assert "set-cookie" not in page.headers
    assert "<script>alert(1)" not in page.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page.text
    assert "<strong>bold</strong>" in page.text
    assert f'<meta property="og:url" content="http://test/s/{share["id"]}">' in page.text


@pytest.mark.asyncio
async def test_unknown_or_malformed_links_are_a_404_page(world: World) -> None:
    c = world.client
    for share_id in ("a" * 22, "x%3Cscript%3E", "short", "a" * 65):
        page = await c.get(f"/s/{share_id}")
        assert page.status_code == 404
        assert page.headers["x-robots-tag"] == "noindex, nofollow"
        assert "<script>" not in page.text
        assert (await c.get(f"/shares/{share_id}")).status_code == 404


@pytest.mark.asyncio
async def test_page_assets_are_served_and_nothing_else(world: World) -> None:
    c = world.client
    script = await c.get("/s/assets/share.js")
    preview = await c.get("/s/assets/preview.png")

    assert script.status_code == 200 and "katex" in script.text
    assert preview.status_code == 200 and preview.content.startswith(b"\x89PNG")
    assert (await c.get("/s/assets/..%2F..%2Fmain.py")).status_code == 404
    assert (await c.get("/s/assets/models.py")).status_code == 404


@pytest.mark.asyncio
async def test_app_link_files_are_served_only_when_configured(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = world.client
    assert (await c.get("/.well-known/apple-app-site-association")).status_code == 404
    assert (await c.get("/.well-known/assetlinks.json")).status_code == 404

    _flag(monkeypatch, "APPLE_TEAM_ID", "TEAM123")
    _flag(monkeypatch, "ANDROID_CERT_SHA256", "AA:BB")
    aasa = await c.get("/.well-known/apple-app-site-association")
    links = await c.get("/.well-known/assetlinks.json")

    assert aasa.status_code == 200 and aasa.headers["content-type"] == "application/json"
    assert aasa.json()["applinks"]["details"][0]["appIDs"] == ["TEAM123.com.raylem.app"]
    assert links.json()[0]["target"]["sha256_cert_fingerprints"] == ["AA:BB"]


@pytest.mark.asyncio
async def test_share_links_off_answers_every_route_404(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, a, data = world.client, world.a, world.a_data
    share = await _share(world)
    _flag(monkeypatch, "SHARE_LINKS_ENABLED", "false")

    assert (await c.post(f"/chats/{data.chat_id}/share", headers=a.headers)).status_code == 404
    assert (await c.get("/chats/shares", headers=a.headers)).status_code == 404
    assert (await c.get(f"/shares/{share['id']}")).status_code == 404
    assert (await c.get(f"/s/{share['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_creating_links_is_rate_limited(world: World) -> None:
    from app.modules.sharing.service import SHARE_CREATES_PER_HOUR

    c, a, data = world.client, world.a, world.a_data
    await world.redis.set(f"rate:share:{a.id}", SHARE_CREATES_PER_HOUR)

    refused = await c.post(f"/chats/{data.chat_id}/share", headers=a.headers)

    assert refused.status_code == 429
    # Its own code: the phone says the hourly limit, with no Retry (#2834).
    assert refused.json()["detail"]["code"] == "share_rate_limited"
    assert await _share_count(data.chat_id) == 0
