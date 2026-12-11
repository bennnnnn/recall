"""PostgreSQL: facts about what the user is doing now fade (owner, 2026-12-11)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.orm import Memory
from app.modules.memory.fading import FADE_AFTER_DAYS, fade_stale_facts
from app.modules.memory.ops import EXPLICIT_IMPORTANCE, exact_fact
from app.repositories import users as users_repo

_NOW = datetime(2026, 12, 11, 12, tzinfo=UTC)


async def _fact(session, user_id, text: str, topic: str, days_ago: int, importance=0.6) -> Memory:
    memory = Memory(
        user_id=user_id,
        text=text,
        topic=topic,
        type="project" if topic in ("recent-work", "side-projects") else "fact",
        importance=importance,
        last_confirmed_at=_NOW - timedelta(days=days_ago),
    )
    session.add(memory)
    await session.flush()
    return memory


@pytest.mark.asyncio
async def test_current_work_and_plans_fade_and_who_they_are_never_does(db_session):
    user = await users_repo.create(
        db_session,
        email=f"{uuid4()}@example.com",
        name="Test User",
        avatar_url=None,
        google_sub=str(uuid4()),
    )
    old = await _fact(db_session, user.id, "User is building an invoicing app", "recent-work", 61)
    fresh = await _fact(db_session, user.id, "User is fixing a faucet", "recent-work", 59)
    goal = await _fact(db_session, user.id, "User wants to run a 10k", "goals", 181)
    kept = await _fact(
        db_session,
        user.id,
        "User wants to learn Spanish",
        "goals",
        400,
        importance=EXPLICIT_IMPORTANCE,
    )
    home = await _fact(db_session, user.id, "User lives in Addis Ababa", "profile", 900)
    likes = await _fact(db_session, user.id, "User likes jazz", "interests", 900)

    ids = {
        name: fact.id
        for name, fact in {
            "old": old,
            "fresh": fresh,
            "goal": goal,
            "kept": kept,
            "home": home,
            "likes": likes,
        }.items()
    }
    changed = await fade_stale_facts(db_session, _NOW, limit=10_000)
    assert changed.count(user.id) == 2

    rows = await db_session.execute(
        select(Memory).where(Memory.user_id == user.id).execution_options(populate_existing=True)
    )
    loaded = {memory.id: memory for memory in rows.scalars()}
    status = {memory_id: memory.status for memory_id, memory in loaded.items()}
    assert status[ids["old"]] == status[ids["goal"]] == "superseded"
    for stays in ("fresh", "kept", "home", "likes"):
        assert status[ids[stays]] == "active"
    # Said again, a faded fact is no match to keep it faded: it is saved afresh.
    faded = loaded[ids["old"]]
    assert exact_fact([faded], faded.text) is None


def test_only_pages_about_now_fade() -> None:
    assert set(FADE_AFTER_DAYS) == {"recent-work", "schedule", "goals", "side-projects"}


@pytest.mark.asyncio
async def test_deleting_a_fact_said_again_deletes_its_faded_copy(db_session):
    """Review of #3012: a faded row had no successor, so no delete reached it."""
    from app.modules.memory.erase import delete_fact_rows
    from app.modules.memory.writes_repository import MemoryFactWrite, apply_fact_ops

    user = await users_repo.create(
        db_session,
        email=f"{uuid4()}@example.com",
        name="Test User",
        avatar_url=None,
        google_sub=str(uuid4()),
    )
    user_id = user.id
    faded = await _fact(db_session, user_id, "User is building an invoicing app", "recent-work", 90)
    faded_id = faded.id
    await fade_stale_facts(db_session, _NOW, limit=10_000)
    add = MemoryFactWrite(
        op="add",
        text="User is building an invoicing app",
        type="project",
        topic="recent-work",
        confidence=0.9,
        importance=0.6,
    )
    (new_id,) = await apply_fact_ops(db_session, user_id, [add], None, active_cap=150)
    removed = await delete_fact_rows(db_session, user_id, new_id, purge=False)
    assert faded_id in removed


@pytest.mark.asyncio
async def test_nothing_fades_while_memory_is_off(db_session):
    user = await users_repo.create(
        db_session,
        email=f"{uuid4()}@example.com",
        name="Test User",
        avatar_url=None,
        google_sub=str(uuid4()),
    )
    user.memory_enabled = False
    await db_session.flush()
    user_id = user.id
    await _fact(db_session, user_id, "User is building an invoicing app", "recent-work", 90)
    changed = await fade_stale_facts(db_session, _NOW, limit=10_000)
    assert user_id not in changed
