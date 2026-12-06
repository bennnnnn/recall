"""A muted fact (recheck's verdict) is on no Memory list and can't be unmuted, yet every way
the user erases memory still erases it (owner, 2026-12-05: no mute or unmute on the page).

The account export holding it is ``test_account_export``; account deletion erasing it is
``test_account_delete``; a forget reaching it is ``test_erase_db`` and ``test_chat_command``.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.models.orm import Memory

from .conftest import World

_CHESS = "User plays chess on weekends"
_CHECKERS = "User plays checkers with their son"
_MARATHON = "User wants to run a marathon"


async def _add_facts(world: World) -> dict[str, Memory]:
    """An interests page with one fact in use and one muted; a goals page all muted."""
    facts = {
        _CHESS: Memory(user_id=world.a.id, type="fact", topic="interests", text=_CHESS),
        _CHECKERS: Memory(
            user_id=world.a.id, type="fact", topic="interests", text=_CHECKERS, status="muted"
        ),
        _MARATHON: Memory(
            user_id=world.a.id, type="focus", topic="goals", text=_MARATHON, status="muted"
        ),
    }
    async with SessionLocal() as session:
        session.add_all(facts.values())
        await session.commit()
    return facts


async def _texts(world: World, **where: str) -> set[str]:
    async with SessionLocal() as session:
        rows = await session.execute(
            select(Memory.text).where(
                Memory.user_id == world.a.id, *(getattr(Memory, k) == v for k, v in where.items())
            )
        )
        return set(rows.scalars().all())


@pytest.mark.asyncio
async def test_the_memory_lists_hold_only_the_facts_in_use(world: World) -> None:
    c, a = world.client, world.a
    await _add_facts(world)

    documents = (await c.get("/memories/documents", headers=a.headers)).json()
    listed = (await c.get("/memories", headers=a.headers)).json()

    pages = {
        page["key"]: [fact["text"] for fact in page["facts"]] for page in documents["documents"]
    }
    assert pages["interests"] == [_CHESS]
    # A page whose every fact is muted is not listed, as a page with no facts.
    assert "goals" not in pages
    assert all(
        fact["status"] == "active" for page in documents["documents"] for fact in page["facts"]
    )
    for body in (documents, listed):
        assert _CHECKERS not in json.dumps(body)
        assert _MARATHON not in json.dumps(body)
    assert _CHESS in {fact["text"] for fact in listed}


@pytest.mark.asyncio
async def test_a_fact_can_not_be_muted_or_unmuted_over_the_api(world: World) -> None:
    c, a = world.client, world.a
    facts = await _add_facts(world)

    for fact, body in [
        (facts[_CHECKERS], {"status": "active"}),
        (facts[_CHESS], {"status": "muted"}),
        (facts[_CHECKERS], {"text": "User plays checkers", "status": "active"}),
    ]:
        response = await c.patch(f"/memories/{fact.id}", json=body, headers=a.headers)
        assert response.status_code == 422, (body, response.text)

    async with SessionLocal() as session:
        statuses = {
            row.text: row.status
            for row in (
                await session.execute(select(Memory).where(Memory.user_id == a.id))
            ).scalars()
        }
    assert statuses[_CHECKERS] == "muted" and statuses[_CHESS] == "active"


@pytest.mark.asyncio
async def test_clearing_a_page_erases_its_muted_facts_too(world: World) -> None:
    c, a = world.client, world.a
    await _add_facts(world)

    response = await c.delete("/memories/documents/interests", headers=a.headers)

    assert response.status_code == 204
    assert await _texts(world, topic="interests") == set()
    # Another page's facts stay.
    assert await _texts(world, topic="goals") == {_MARATHON}


@pytest.mark.asyncio
async def test_reset_memory_erases_muted_facts_too(world: World) -> None:
    c, a = world.client, world.a
    await _add_facts(world)

    response = await c.request("DELETE", "/memories", json={"confirm": "delete"}, headers=a.headers)

    assert response.status_code == 204
    async with SessionLocal() as session:
        left = await session.execute(
            select(func.count()).select_from(Memory).where(Memory.user_id == a.id)
        )
        assert left.scalar() == 0
