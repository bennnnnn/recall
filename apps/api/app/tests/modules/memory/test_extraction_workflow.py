"""Memory extraction after a turn: what is learned, written, re-embedded or skipped."""

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.memory.text import embedding_text_hash
from app.tests.fakes import FakeSessionCM, fake_session, redis_mock
from app.tests.modules.memory.embedding_support import EMBED_MANY, embed_each

# Mocked ops stand for a model that quoted the user (conftest.quoting_model).
pytestmark = pytest.mark.usefixtures("quoting_model")


def _memory_extraction_sessions(*, count: int = 1) -> tuple[AsyncMock, list[FakeSessionCM]]:
    session = fake_session()
    return session, [FakeSessionCM(session) for _ in range(count)]


@pytest.fixture(autouse=True)
def _memory_persistence_gate_enabled():
    with patch("app.modules.memory.repository.lock_memory_enabled", AsyncMock(return_value=True)):
        yield


@pytest.fixture
def embedding_write():
    with patch("app.modules.memory.repository.update_embedding_if_current", AsyncMock()) as write:
        yield write


@pytest.fixture(autouse=True)
def _memory_write_lock_always_free():
    """extract_and_store_memories now acquires memwrite:{user_id} before its
    read-modify-write section (guards against a concurrent consolidation
    pass racing it). These tests exercise extraction logic, not Redis
    locking, so default the lock to always-acquired;
    test_extract_and_store_skips_when_write_lock_held overrides this to test
    the lock-held path specifically."""
    with (
        patch(
            "app.modules.memory.extraction_workflow.acquire_memory_write_lock",
            AsyncMock(return_value=True),
        ),
        patch("app.modules.memory.extraction_workflow.release_memory_write_lock", AsyncMock()),
        patch(
            "app.modules.memory.extract_backlog.chat_history.user_lines_since",
            AsyncMock(return_value=[]),
        ),
        patch(
            "app.modules.memory.extract_backlog.get_redis_client",
            MagicMock(return_value=redis_mock(get=None)),
        ),
    ):
        yield


# ── background: memory extraction ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_extract_and_store_no_result():
    from app.modules.memory.extraction_workflow import extract_and_store_memories

    settings = Settings(memory_min_confidence=0.5)
    _, session_locals = _memory_extraction_sessions()
    with (
        patch(
            "app.modules.memory.extraction_workflow.SessionLocal",
            side_effect=session_locals,
        ),
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True,
                    memory_include_sensitive=True,
                    memory_edited_at=None,
                    memory_on_since=None,
                )
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memory_llm.revise_memory_facts",
            AsyncMock(return_value=None),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_for_user",
            AsyncMock(return_value=[]),
        ),
    ):
        # should not raise
        await extract_and_store_memories(
            settings, user_id=uuid4(), chat_id=uuid4(), transcript="hello"
        )


@pytest.mark.asyncio
async def test_the_extraction_prompt_lists_each_saved_fact_without_its_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every turn's pass sends every saved fact. An op names the fact it changes by its
    text, so a row id (and JSON spacing) only cost tokens: about 34 a fact, a third of
    the call at 40 facts."""
    from app.gateways import litellm_gateway, mock_llm
    from app.modules.memory import llm as memory_llm
    from app.modules.memory.extraction_workflow import load_memory_snapshot

    rows = [
        SimpleNamespace(
            id=uuid4(),
            type="fact",
            topic="notes",
            text=f"User fact {i}",
            last_confirmed_at=None,
            slot=None,
        )
        for i in range(40)
    ]
    with (
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True,
                    memory_include_sensitive=True,
                    memory_edited_at=None,
                    memory_on_since=None,
                )
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_for_user",
            AsyncMock(return_value=rows),
        ),
    ):
        snapshot = await load_memory_snapshot(fake_session(), uuid4())
    captured: dict[str, Any] = {}

    async def complete(**call: Any) -> None:
        captured.update(call)

    monkeypatch.setattr(mock_llm, "should_mock_llm", lambda _settings: False)
    monkeypatch.setattr(litellm_gateway, "complete_structured", complete)
    await memory_llm.revise_memory_facts(
        Settings(),
        "User: I moved to Paris",
        existing_facts=snapshot.prompt_facts,
    )
    prompt = captured["messages"][1]["content"]
    facts = prompt.split("Existing facts JSON:\n", 1)[1].split("\n\n", 1)[0]
    assert json.loads(facts) == [
        {"type": "fact", "topic": "notes", "text": row.text} for row in rows
    ]
    assert not any(str(row.id) in prompt for row in rows)
    # The labels around each fact's text: 42 characters (94 with the id and spaces).
    assert len(facts) - sum(len(row.text) for row in rows) <= 43 * len(rows)


@pytest.mark.asyncio
async def test_extract_and_store_filters_confidence():
    from app.modules.memory.extraction_workflow import extract_and_store_memories
    from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult

    settings = Settings(memory_min_confidence=0.7)
    extraction = MemoryFactUpdateResult(
        ops=[
            MemoryFactOp(op="add", type="fact", text="Uses Vim daily.", confidence=0.9),
            MemoryFactOp(op="add", type="fact", text="Low conf fact.", confidence=0.3),
        ]
    )
    apply = AsyncMock()
    _, session_locals = _memory_extraction_sessions()
    with (
        patch(
            "app.modules.memory.extraction_workflow.SessionLocal",
            side_effect=session_locals,
        ),
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True,
                    memory_include_sensitive=True,
                    memory_edited_at=None,
                    memory_on_since=None,
                )
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_for_user",
            AsyncMock(return_value=[]),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memory_llm.revise_memory_facts",
            AsyncMock(return_value=extraction),
        ),
        patch("app.modules.memory.extraction_workflow.apply_memory_facts", apply),
    ):
        await extract_and_store_memories(
            settings, user_id=uuid4(), chat_id=uuid4(), transcript="I like using Vim daily."
        )
    apply.assert_awaited_once()
    writes = apply.await_args.kwargs["writes"]
    assert len(writes) == 1
    assert writes[0].text == "Uses Vim daily"


@pytest.mark.asyncio
async def test_a_pass_runs_its_reads_and_holds_its_forgets():
    """The pass gives the model the user's forget lines, settles its ops, drops a passing
    restatement, and starts and ends the holds its reads found (``pass_reads``)."""
    from app.modules.memory.extraction_workflow import extract_and_store_memories
    from app.modules.memory.pass_reads import ForgetChanges, Restated
    from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult

    held = ("deja de mencionar mi trabajo",)
    extraction = MemoryFactUpdateResult(
        ops=[
            MemoryFactOp(op="add", type="fact", text="User works night shifts", confidence=0.9),
            MemoryFactOp(op="add", type="fact", text="User has an exam", confidence=0.9),
        ]
    )

    async def settled(_settings, ops, **_kwargs):
        return ops

    async def restated(_settings, writes, **kwargs):
        assert kwargs["forgotten"] == held
        kept = [w for w in writes if "night" not in w.text]
        return Restated(kept=kept, gone=1, news=kept)

    revise = AsyncMock(return_value=extraction)
    apply = AsyncMock()
    note, retire = AsyncMock(), AsyncMock()
    changes = ForgetChanges(noted=["olvida lo del banco"], retired=[held[0]])
    _, session_locals = _memory_extraction_sessions()
    workflow = "app.modules.memory.extraction_workflow"
    with (
        patch(f"{workflow}.SessionLocal", side_effect=session_locals),
        patch(
            f"{workflow}.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True,
                    memory_include_sensitive=True,
                    memory_edited_at=None,
                    memory_on_since=None,
                )
            ),
        ),
        patch(
            f"{workflow}.memories_repo.list_for_user",
            AsyncMock(
                return_value=[
                    SimpleNamespace(
                        id=uuid4(),
                        type="fact",
                        topic="notes",
                        text="User likes tea",
                        last_confirmed_at=None,
                        slot=None,
                        status="active",
                        sensitivity="normal",
                        importance=0.5,
                    )
                ]
            ),
        ),
        patch(f"{workflow}.forget_asks", AsyncMock(return_value=held)),
        patch(f"{workflow}.memory_llm.revise_memory_facts", revise),
        patch(f"{workflow}.settled_ops", AsyncMock(side_effect=settled)) as settle,
        patch(f"{workflow}.without_restated", AsyncMock(side_effect=restated)),
        patch(f"{workflow}.forget_changes", AsyncMock(return_value=changes)) as reads,
        patch(f"{workflow}.note_forget_ask", note),
        patch(f"{workflow}.retire_forget_ask", retire),
        patch(f"{workflow}.apply_memory_facts", apply),
    ):
        await extract_and_store_memories(
            Settings(),
            user_id=uuid4(),
            chat_id=uuid4(),
            transcript="tengo examen y mañana entro de noche otra vez",
        )
    assert revise.await_args.kwargs["forgotten"] == held
    settle.assert_awaited_once()
    assert [w.text for w in apply.await_args.kwargs["writes"]] == ["User has an exam"]
    # Only the news may end a hold.
    assert [w.text for w in reads.await_args.args[2]] == ["User has an exam"]
    assert note.await_args.args[1] == "olvida lo del banco"
    assert retire.await_args.args[1] == held[0]


@pytest.mark.asyncio
async def test_extract_and_store_swallows_exception():
    from app.modules.memory.extraction_workflow import extract_and_store_memories

    settings = Settings()
    _, session_locals = _memory_extraction_sessions()
    with (
        patch(
            "app.modules.memory.extraction_workflow.SessionLocal",
            side_effect=session_locals,
        ),
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True,
                    memory_include_sensitive=True,
                    memory_edited_at=None,
                    memory_on_since=None,
                )
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memory_llm.revise_memory_facts",
            AsyncMock(side_effect=RuntimeError("boom")),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_for_user",
            AsyncMock(return_value=[]),
        ),
    ):
        with pytest.raises(RuntimeError, match="boom"):
            await extract_and_store_memories(
                settings, user_id=uuid4(), chat_id=uuid4(), transcript="I like Python a lot."
            )


@pytest.mark.parametrize("memory_enabled", [False, True])
@pytest.mark.asyncio
async def test_extract_and_store_learns_nothing_while_memory_is_off(memory_enabled):
    """A job queued before memory was switched off reads and writes nothing. The same
    lines with memory on are the control: they reach the model and the write."""
    from app.modules.memory.extraction_workflow import extract_and_store_memories
    from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult

    settings = Settings(memory_min_confidence=0.4)
    learned = MemoryFactUpdateResult(
        ops=[MemoryFactOp(op="add", type="fact", text="Works at Uber", confidence=0.9)]
    )
    revise = AsyncMock(return_value=learned)
    write = AsyncMock(return_value=[])
    _, session_locals = _memory_extraction_sessions(count=3)
    with (
        patch(
            "app.modules.memory.extraction_workflow.SessionLocal",
            side_effect=session_locals,
        ),
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=memory_enabled, memory_edited_at=None, memory_on_since=None
                )
            ),
        ),
        patch("app.modules.memory.extraction_workflow.memory_llm.revise_memory_facts", revise),
        patch("app.modules.memory.extraction_workflow.apply_memory_facts", write),
    ):
        await extract_and_store_memories(
            settings,
            user_id=uuid4(),
            chat_id=uuid4(),
            transcript="I live in Austin and work at Uber.",
        )

    assert revise.await_count == int(memory_enabled)
    assert write.await_count == int(memory_enabled)


@pytest.mark.asyncio
async def test_extract_and_store_skips_when_write_lock_held():
    """BUG FIX: without a lock, extraction and a concurrently-running
    consolidation pass for the same user can both read the same prior
    section text and whichever commits last silently discards the other's
    write. When memwrite:{user_id} is already held (by consolidation or
    another extraction), this run must skip entirely — no LLM call, no DB
    write — rather than proceed unprotected.

    Uses plain (non-raising) mocks and asserts they were never awaited,
    rather than side_effect=AssertionError, because extract_and_store_memories
    swallows all internal exceptions (Golden Rule 4) — a raised AssertionError
    would just be caught and logged, silently passing even pre-fix."""
    from app.modules.memory.extraction_workflow import extract_and_store_memories

    settings = Settings()
    get_by_id = AsyncMock()
    revise = AsyncMock()
    upsert = AsyncMock()
    with (
        patch(
            "app.modules.memory.extraction_workflow.acquire_memory_write_lock",
            AsyncMock(return_value=False),
        ),
        patch("app.modules.memory.extraction_workflow.users_repo.get_by_id", get_by_id),
        patch("app.modules.memory.extraction_workflow.memory_llm.revise_memory_facts", revise),
        patch("app.modules.memory.extraction_workflow.apply_memory_facts", upsert),
    ):
        await extract_and_store_memories(settings, user_id=uuid4(), chat_id=uuid4(), transcript="t")

    get_by_id.assert_not_awaited()
    revise.assert_not_awaited()
    upsert.assert_not_awaited()


@pytest.mark.asyncio
async def test_extract_and_store_reembeds_when_text_changed(embedding_write):
    from app.modules.memory.extraction_workflow import extract_and_store_memories
    from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult

    settings = Settings(memory_min_confidence=0.4)
    extraction = MemoryFactUpdateResult(
        ops=[
            MemoryFactOp(
                op="update",
                type="preference",
                text="likes TypeScript",
                confidence=0.9,
                match_text="likes Python",
            )
        ]
    )
    memory_id = uuid4()
    existing = MagicMock()
    existing.id = memory_id
    existing.type = "preference"
    existing.text = "likes Python"
    updated = MagicMock()
    updated.id = memory_id
    updated.type = "preference"
    updated.text = "likes TypeScript"
    updated.embedding = [0.1, 0.2]
    updated.embedding_text_hash = "stale"

    embed_calls = AsyncMock(return_value=[0.9, 0.8])
    _, session_locals = _memory_extraction_sessions(count=3)
    with (
        patch(
            "app.modules.memory.extraction_workflow.SessionLocal",
            side_effect=session_locals,
        ),
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True,
                    memory_include_sensitive=True,
                    memory_edited_at=None,
                    memory_on_since=None,
                )
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_for_user",
            AsyncMock(return_value=[existing]),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_embed_state",
            AsyncMock(
                return_value=[
                    (
                        updated.id,
                        updated.text,
                        updated.embedding is not None,
                        updated.embedding_text_hash,
                    )
                ]
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memory_llm.revise_memory_facts",
            AsyncMock(return_value=extraction),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.apply_writes",
            AsyncMock(return_value=[memory_id]),
        ),
        patch("app.modules.memory.cache.invalidate_memory_block", AsyncMock()),
        patch(EMBED_MANY, embed_each(embed_calls)),
    ):
        await extract_and_store_memories(
            settings, user_id=uuid4(), chat_id=uuid4(), transcript="I like TypeScript now."
        )

    embed_calls.assert_awaited_once()
    embedding_write.assert_awaited_once()
    assert embedding_write.await_args.args[2:] == (
        updated.id,
        updated.text,
        [0.9, 0.8],
        embedding_text_hash(updated.text),
    )
    assert embedding_write.await_args.kwargs == {"commit": False}


@pytest.mark.asyncio
async def test_extract_and_store_reembeds_when_pgvector_missing(embedding_write):
    from app.modules.memory.extraction_workflow import extract_and_store_memories
    from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult

    settings = Settings(memory_min_confidence=0.4)
    extraction = MemoryFactUpdateResult(
        ops=[MemoryFactOp(op="add", type="preference", text="likes TypeScript", confidence=0.9)]
    )
    memory_id = uuid4()
    existing = MagicMock()
    existing.id = memory_id
    existing.type = "preference"
    existing.text = "likes TypeScript"
    updated = MagicMock()
    updated.id = memory_id
    updated.type = "preference"
    updated.text = "likes TypeScript"
    updated.embedding = None
    updated.embedding_text_hash = None

    embed_calls = AsyncMock(return_value=[0.9, 0.8])
    _, session_locals = _memory_extraction_sessions(count=3)
    with (
        patch(
            "app.modules.memory.extraction_workflow.SessionLocal",
            side_effect=session_locals,
        ),
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True,
                    memory_include_sensitive=True,
                    memory_edited_at=None,
                    memory_on_since=None,
                )
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_for_user",
            AsyncMock(return_value=[existing]),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_embed_state",
            AsyncMock(
                return_value=[
                    (
                        updated.id,
                        updated.text,
                        updated.embedding is not None,
                        updated.embedding_text_hash,
                    )
                ]
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memory_llm.revise_memory_facts",
            AsyncMock(return_value=extraction),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.apply_writes",
            AsyncMock(return_value=[memory_id]),
        ),
        patch("app.modules.memory.cache.invalidate_memory_block", AsyncMock()),
        patch(EMBED_MANY, embed_each(embed_calls)),
    ):
        await extract_and_store_memories(
            settings, user_id=uuid4(), chat_id=uuid4(), transcript="I like TypeScript now."
        )

    embed_calls.assert_awaited_once()
    embedding_write.assert_awaited_once()
    assert embedding_write.await_args.args[2:] == (
        updated.id,
        updated.text,
        [0.9, 0.8],
        embedding_text_hash(updated.text),
    )
    assert embedding_write.await_args.kwargs == {"commit": False}


@pytest.mark.asyncio
async def test_extract_and_store_reembeds_stale_hash_even_when_text_unchanged_this_pass(
    embedding_write,
):
    from app.modules.memory.extraction_workflow import extract_and_store_memories
    from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult

    settings = Settings(memory_min_confidence=0.4)
    extraction = MemoryFactUpdateResult(
        ops=[MemoryFactOp(op="add", type="preference", text="likes TypeScript", confidence=0.9)]
    )
    memory_id = uuid4()
    existing = MagicMock()
    existing.id = memory_id
    existing.type = "preference"
    existing.text = "likes TypeScript"
    updated = MagicMock()
    updated.id = memory_id
    updated.type = "preference"
    updated.text = "likes TypeScript"
    updated.embedding = [0.1, 0.2]
    updated.embedding_text_hash = "stale-hash-from-a-failed-embed"

    embed_calls = AsyncMock(return_value=[0.9, 0.8])
    _, session_locals = _memory_extraction_sessions(count=3)
    with (
        patch(
            "app.modules.memory.extraction_workflow.SessionLocal",
            side_effect=session_locals,
        ),
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True,
                    memory_include_sensitive=True,
                    memory_edited_at=None,
                    memory_on_since=None,
                )
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_for_user",
            AsyncMock(return_value=[existing]),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_embed_state",
            AsyncMock(
                return_value=[
                    (
                        updated.id,
                        updated.text,
                        updated.embedding is not None,
                        updated.embedding_text_hash,
                    )
                ]
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memory_llm.revise_memory_facts",
            AsyncMock(return_value=extraction),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.apply_writes",
            AsyncMock(return_value=[memory_id]),
        ),
        patch("app.modules.memory.cache.invalidate_memory_block", AsyncMock()),
        patch(EMBED_MANY, embed_each(embed_calls)),
    ):
        await extract_and_store_memories(
            settings, user_id=uuid4(), chat_id=uuid4(), transcript="I like TypeScript now."
        )

    embed_calls.assert_awaited_once()
    embedding_write.assert_awaited_once()
    assert embedding_write.await_args.args[2:] == (
        updated.id,
        updated.text,
        [0.9, 0.8],
        embedding_text_hash(updated.text),
    )
    assert embedding_write.await_args.kwargs == {"commit": False}


@pytest.mark.asyncio
async def test_extract_and_store_releases_db_before_provider_io_without_write_commit():
    from app.modules.memory.extraction_workflow import extract_and_store_memories

    session = AsyncMock()
    session.commit = AsyncMock()
    db_open_during_extract: list[bool] = []

    class _OpenTrackingSessionCM(FakeSessionCM):
        open = False

        async def __aenter__(self) -> AsyncMock:
            self.open = True
            return await super().__aenter__()

        async def __aexit__(self, *args: object) -> bool:
            self.open = False
            return False

    load_cm = _OpenTrackingSessionCM(session)

    async def fake_revise(*_args: object, **_kwargs: object) -> None:
        db_open_during_extract.append(load_cm.open)
        return None

    with (
        patch("app.modules.memory.extraction_workflow.SessionLocal", return_value=load_cm),
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True,
                    memory_include_sensitive=True,
                    memory_edited_at=None,
                    memory_on_since=None,
                )
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_for_user",
            AsyncMock(return_value=[]),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memory_llm.revise_memory_facts",
            AsyncMock(side_effect=fake_revise),
        ),
    ):
        await extract_and_store_memories(
            Settings(),
            user_id=uuid4(),
            chat_id=uuid4(),
            transcript="I like short answers.",
        )

    assert db_open_during_extract == [False]
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("line", "reads_facts"),
    [("thanks!", False), ("ok", False), ("I just moved to Lisbon for work", True)],
)
async def test_a_pass_reads_the_saved_facts_only_for_lines_the_model_sees(
    line: str, reads_facts: bool
) -> None:
    """A "thanks" read the user's every fact (up to 150 rows)
    before the pass found nothing to learn and moved on."""
    from app.modules.memory.extraction_workflow import extract_and_store_memories

    facts = AsyncMock(return_value=[])
    revise = AsyncMock(return_value=None)
    _, session_locals = _memory_extraction_sessions()
    with (
        patch("app.modules.memory.extraction_workflow.SessionLocal", side_effect=session_locals),
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True, memory_edited_at=None, memory_on_since=None
                )
            ),
        ),
        patch("app.modules.memory.extraction_workflow.memories_repo.list_for_user", facts),
        patch("app.modules.memory.extraction_workflow.memory_llm.revise_memory_facts", revise),
    ):
        await extract_and_store_memories(
            Settings(), user_id=uuid4(), chat_id=uuid4(), transcript=f"User: {line}"
        )
    assert (facts.await_count, revise.await_count) == ((1, 1) if reads_facts else (0, 0))


@pytest.mark.asyncio
async def test_a_pass_that_gives_way_to_a_forget_writes_nothing_and_keeps_its_lines():
    """S7: "remember …", then "forget that" while this pass asks its model. The forget waits
    on the lock this pass holds: the call stops, nothing is written, the lines stay unread
    (no failed pass is counted), and the job runs again after a backoff."""
    import asyncio

    from app.modules.memory import locks
    from app.modules.memory.extraction_workflow import extract_and_store_memories

    user_id = uuid4()
    await locks.note_user_write_waiting(user_id)

    async def slow_model(*_args, **_kwargs):
        await asyncio.sleep(30)

    apply, failed = AsyncMock(), AsyncMock()
    _, session_locals = _memory_extraction_sessions(count=2)
    with (
        patch("app.modules.memory.extraction_workflow.SessionLocal", side_effect=session_locals),
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True,
                    memory_include_sensitive=True,
                    memory_edited_at=None,
                    memory_on_since=None,
                )
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_for_user",
            AsyncMock(return_value=[]),
        ),
        patch("app.modules.memory.extraction_workflow.memory_llm.revise_memory_facts", slow_model),
        patch("app.modules.memory.extraction_workflow.apply_memory_facts", apply),
        patch("app.modules.memory.extraction_workflow.note_failed_extract_pass", failed),
    ):
        outcome = await extract_and_store_memories(
            Settings(memory_pass_yield_seconds=0),
            user_id=user_id,
            chat_id=uuid4(),
            transcript="User: remember that I am studying for my grade 12 national exam in June",
        )

    assert outcome == "skipped_lock"
    apply.assert_not_awaited()
    failed.assert_not_awaited()


def _screened_pass_patches(extraction: Any, apply: AsyncMock, *, include_sensitive: bool) -> Any:
    from contextlib import ExitStack

    stack = ExitStack()
    _, session_locals = _memory_extraction_sessions(count=2)
    owner = MagicMock(
        memory_enabled=True,
        memory_include_sensitive=include_sensitive,
        memory_edited_at=None,
        memory_on_since=None,
    )
    for target, value in (
        ("SessionLocal", MagicMock(side_effect=session_locals)),
        ("users_repo.get_by_id", AsyncMock(return_value=owner)),
        ("memories_repo.list_for_user", AsyncMock(return_value=[])),
        ("memory_llm.revise_memory_facts", AsyncMock(return_value=extraction)),
        ("apply_memory_facts", apply),
    ):
        stack.enter_context(patch(f"app.modules.memory.extraction_workflow.{target}", value))
    return stack


@pytest.mark.asyncio
async def test_a_pass_writes_no_fact_the_sentence_reads_call_passing_or_keep_sexual():
    """The pass runs every fact through the sentence read (``lasting_facts``) before it
    writes: a mood both reads call passing never reaches the write, nor a sexual fact
    with Include sensitive topics off."""
    from app.modules.memory import lasting_facts
    from app.modules.memory.extraction_workflow import extract_and_store_memories
    from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult

    extraction = MemoryFactUpdateResult(
        ops=[
            MemoryFactOp(op="add", type="fact", text="Uses Vim daily.", confidence=0.9),
            MemoryFactOp(op="add", type="fact", text="Is bored right now.", confidence=0.9),
            MemoryFactOp(op="add", type="fact", text="Is into feet.", confidence=0.9),
        ]
    )
    labels = {
        "Is bored right now": {"lasting": "passing"},
        "Is into feet": {"lasting": "lasting", "sexual": "yes"},
    }

    async def read(**call: Any) -> Any:
        listed = call["messages"][1]["content"].splitlines()
        texts = [line.split(". ", 1)[1] for line in listed if line[:1].isdigit()]
        return call["schema"].model_validate(
            {
                "facts": [
                    {"fact": n, **labels.get(text, {"lasting": "lasting"})}
                    for n, text in enumerate(texts, start=1)
                ]
            }
        )

    apply = AsyncMock()
    with (
        _screened_pass_patches(extraction, apply, include_sensitive=False),
        patch.object(lasting_facts.litellm_gateway, "complete_structured", side_effect=read),
    ):
        await extract_and_store_memories(
            Settings(mock_llm_enabled=False),
            user_id=uuid4(),
            chat_id=uuid4(),
            transcript="I use Vim daily. I'm bored right now. I'm into feet.",
        )
    assert [write.text for write in apply.await_args.kwargs["writes"]] == ["Uses Vim daily"]


@pytest.mark.asyncio
async def test_a_pass_gives_way_to_a_forget_during_the_sentence_read():
    """A forget that arrives after the model answered waits no longer for the sentence
    read than for the model: the read stops and nothing is written."""
    import asyncio

    from app.modules.memory import lasting_facts, locks
    from app.modules.memory.extraction_workflow import extract_and_store_memories
    from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult

    user_id = uuid4()
    extraction = MemoryFactUpdateResult(
        ops=[MemoryFactOp(op="add", type="fact", text="Uses Vim daily.", confidence=0.9)]
    )

    async def slow_read(**_call: Any) -> None:
        await locks.note_user_write_waiting(user_id)
        await asyncio.sleep(30)

    apply = AsyncMock()
    with (
        _screened_pass_patches(extraction, apply, include_sensitive=True),
        patch.object(lasting_facts.litellm_gateway, "complete_structured", side_effect=slow_read),
    ):
        outcome = await extract_and_store_memories(
            Settings(mock_llm_enabled=False, memory_pass_yield_seconds=0),
            user_id=user_id,
            chat_id=uuid4(),
            transcript="I use Vim daily.",
        )
    assert outcome == "skipped_lock"
    apply.assert_not_awaited()
