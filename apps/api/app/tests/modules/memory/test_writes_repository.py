"""Execute conditional memory statements locally; PostgreSQL coverage lives in *_db.py."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.orm import Memory
from app.tests.modules.memory.sections_support import upsert_sections


@pytest.fixture
def memory_sql():
    engine = create_engine("sqlite://")
    Memory.__table__.create(engine)
    with Session(engine, expire_on_commit=False) as sync_session:
        session = AsyncMock(spec=AsyncSession)
        session.execute.side_effect = sync_session.execute
        session.commit.side_effect = sync_session.commit
        session.flush.side_effect = sync_session.flush
        session.add.side_effect = sync_session.add
        session.delete.side_effect = sync_session.delete
        yield sync_session, session
    engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["same", "new_text", "wrong_owner", "wrong_id", "stale_text"])
async def test_conditional_section_update_requires_owned_current_snapshot(memory_sql, change):
    sync_session, session = memory_sql
    owner_id = uuid4()
    row = Memory(
        user_id=owner_id,
        type="fact",
        text="Old fact",
        embedding=[0.1] * 1536,
        embedding_text_hash="old-hash",
    )
    sync_session.add(row)
    sync_session.commit()
    requested_text = "Old fact" if change == "same" else "New fact"
    await upsert_sections(
        session,
        user_id=uuid4() if change == "wrong_owner" else owner_id,
        items=[("fact", requested_text, 0.9, None)],
        expected_sections={
            "fact": (
                uuid4() if change == "wrong_id" else row.id,
                "Stale fact" if change == "stale_text" else "Old fact",
            )
        },
    )
    sync_session.refresh(row, attribute_names=["text", "embedding", "embedding_text_hash"])
    assert row.text == ("New fact" if change == "new_text" else "Old fact")
    assert (row.embedding is None) == (change == "new_text")
    assert row.embedding_text_hash == (None if change == "new_text" else "old-hash")


@pytest.mark.asyncio
async def test_new_section_conflict_preserves_existing_memory(memory_sql):
    sync_session, session = memory_sql
    owner_id = uuid4()
    await upsert_sections(
        session,
        user_id=owner_id,
        items=[("fact", "First fact", 0.9, None)],
        expected_sections={},
    )
    await upsert_sections(
        session,
        user_id=owner_id,
        items=[("fact", "Stale generated fact", 0.9, None)],
        expected_sections={},
    )
    rows = sync_session.query(Memory).filter_by(user_id=owner_id).all()
    assert {row.text for row in rows} == {"First fact", "Stale generated fact"}


@pytest.mark.asyncio
@pytest.mark.parametrize(("cap", "full"), [(150, False), (1, True)])
async def test_the_users_own_remember_brings_back_a_fact_recheck_muted(memory_sql, cap, full):
    """The Memory page has no Unmute (owner, 2026-12-05): "remember I speak Amharic" said of
    a fact recheck muted uses it again, though the pass's snapshot never held it; memory
    full, it stays muted and the turn hears memory is full."""
    from app.modules.memory.ops import EXPLICIT_IMPORTANCE, MEMORY_FULL
    from app.modules.memory.writes_repository import MemoryFactWrite, apply_fact_ops

    sync_session, session = memory_sql
    user_id = uuid4()
    kept = Memory(user_id=user_id, type="fact", text="User likes tea", status="active")
    muted = Memory(user_id=user_id, type="fact", text="User speaks Amharic", status="muted")
    sync_session.add_all([kept, muted])
    sync_session.commit()

    def remember(importance: float) -> list[MemoryFactWrite]:
        return [
            MemoryFactWrite(
                op="add",
                type="fact",
                text="User speaks Amharic",
                confidence=0.9,
                importance=importance,
            )
        ]

    # The model alone saying it again leaves recheck's verdict standing.
    await apply_fact_ops(session, user_id, remember(0.5), None, active_cap=cap)
    sync_session.flush()
    sync_session.refresh(muted)
    assert muted.status == "muted"

    done: list[str] = []
    await apply_fact_ops(
        session,
        user_id,
        remember(EXPLICIT_IMPORTANCE),
        # The pass's snapshot: the facts in use only.
        {kept.id: kept.text},
        active_cap=cap,
        applied=done,
    )
    sync_session.flush()
    sync_session.refresh(muted)
    assert muted.status == ("muted" if full else "active")
    assert done == ([MEMORY_FULL] if full else ["add"])


@pytest.mark.parametrize(
    ("saved", "written", "kept"),
    [
        ("normal", "normal", "normal"),
        ("normal", "health", "health"),
        # A private label survives a rewrite labelled normal (review, #2868).
        ("highly_sensitive", "normal", "highly_sensitive"),
        ("health", "normal", "health"),
        # A private topic may move to another, but never off highly_sensitive.
        ("health", "finance", "finance"),
        ("highly_sensitive", "health", "highly_sensitive"),
        (None, "normal", "normal"),
    ],
)
def test_kept_sensitivity_never_undoes_a_private_label(
    saved: str | None, written: str, kept: str
) -> None:
    from app.modules.memory.writes_repository import _kept_sensitivity

    assert _kept_sensitivity(saved, written) == kept
