"""PostgreSQL, two connections: a fact deleted by hand while an index job stores its line.

The job embedded the line before the delete dropped its snippets, and stored it after
(review of #3229). The user's row orders the two, and the job reads the delete's time once it
holds it.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from app.core.config import Settings
from app.core.db import SessionLocal, engine
from app.models.orm import Memory, Message, MessageChunk, User
from app.modules.account import lifecycle as account_lifecycle
from app.modules.conversation import chats_repository, history_rag, messages_repository
from app.modules.memory import crud
from app.modules.memory import repository as memories_repo
from app.modules.memory.apply import apply_memory_facts
from app.modules.memory.writes_repository import MemoryFactWrite
from app.services.subject_scan import MATH_CAMERA_PROMPT, with_confirmed_reading

SAID = "I have asthma, can I still run a marathon?"


class _Line(NamedTuple):
    user_id: UUID
    message: Message
    fact_id: UUID


@pytest.fixture
async def line(fake_redis: Any) -> AsyncIterator[_Line]:
    """A committed line with the fact read from it; erased afterwards."""
    await engine.dispose(close=False)
    async with SessionLocal() as session:
        user = User(email=f"{uuid4()}@example.com", name="Asthma", google_sub=str(uuid4()))
        session.add(user)
        await session.flush()
        chat = await chats_repository.create(session, user_id=user.id, model="free-chat")
        said_at = datetime.now(UTC) - timedelta(minutes=1)
        message = Message(
            chat_id=chat.id, user_id=user.id, role="user", content=SAID, created_at=said_at
        )
        session.add(message)
        await session.flush()
        fact = Memory(
            user_id=user.id,
            type="fact",
            topic="notes",
            text="User has asthma",
            confidence=1.0,
            source_message_id=message.id,
            source_quote="I have asthma",
        )
        session.add(fact)
        await session.commit()
        made = _Line(user.id, message, fact.id)
    try:
        yield made
    finally:
        async with SessionLocal() as session:
            await account_lifecycle.erase_user_rows(session, made.user_id)
        await engine.dispose(close=False)


async def _index(line: _Line) -> int:
    message = line.message
    chunks: list[tuple[int, str, list[float] | None]] = [(0, f"User: {SAID}", [0.5] * 1536)]
    rows = [(message.id, message.chat_id, "user", chunks)]
    said_at = {message.id: message.created_at}
    return await history_rag._store(Settings(), line.user_id, rows, said_at)


async def _snippets(user_id: UUID) -> list[str]:
    async with SessionLocal() as session:
        found = await session.scalars(
            select(MessageChunk.text).where(MessageChunk.user_id == user_id)
        )
        return list(found)


@pytest.mark.asyncio
async def test_a_store_that_meets_the_delete_waits_and_leaves_the_line_out(line: _Line) -> None:
    async with SessionLocal() as deleting:
        assert await memories_repo.delete_by_id(deleting, line.user_id, line.fact_id, commit=False)
        storing = asyncio.create_task(_index(line))
        await asyncio.sleep(0.3)
        assert not storing.done()
        await history_rag.note_forget(line.user_id, datetime.now(UTC))
        await deleting.commit()
    assert await asyncio.wait_for(storing, 5.0) == 0
    assert await _snippets(line.user_id) == []


@pytest.mark.asyncio
async def test_a_store_that_meets_clear_all_waits_and_leaves_the_line_out(
    line: _Line, monkeypatch: pytest.MonkeyPatch
) -> None:
    clear = memories_repo.delete_all_for_user
    storing: list[asyncio.Task[int]] = []

    async def store_first(*args: Any, **kwargs: Any) -> int:
        storing.append(asyncio.create_task(_index(line)))
        await asyncio.sleep(0.3)
        assert not storing[0].done()
        return await clear(*args, **kwargs)

    # Undone before the fixture erases the account, which clears the facts the same way.
    with monkeypatch.context() as patched:
        patched.setattr("app.modules.memory.repository.delete_all_for_user", store_first)
        async with SessionLocal() as session:
            assert await crud.delete_all_memories(session, line.user_id) == 1
    assert await asyncio.wait_for(storing[0], 5.0) == 0
    assert await _snippets(line.user_id) == []


@pytest.mark.asyncio
async def test_a_delete_after_the_store_drops_the_line(line: _Line) -> None:
    assert await _index(line) == 1
    async with SessionLocal() as session:
        assert await crud.delete_memory(session, line.user_id, line.fact_id)
    assert await _snippets(line.user_id) == []
    # And a job retried after it does not put it back.
    assert await _index(line) == 0


@pytest.mark.asyncio
async def test_a_delete_that_removes_nothing_moves_no_time(line: _Line) -> None:
    async with SessionLocal() as session:
        assert not await crud.delete_memory(session, line.user_id, uuid4())
        assert not await crud.delete_memory_document(session, line.user_id, "goals")
    assert await history_rag.last_forget(line.user_id) is None
    assert await _index(line) == 1


@pytest.mark.asyncio
async def test_clear_all_moves_it(line: _Line) -> None:
    async with SessionLocal() as session:
        assert await crud.delete_all_memories(session, line.user_id) == 1
    assert await _index(line) == 0


async def _say(
    line: _Line, role: str, content: str, at: datetime, turn: UUID | None = None
) -> Message:
    async with SessionLocal() as session:
        message = Message(
            chat_id=line.message.chat_id,
            user_id=line.user_id,
            role=role,
            content=content,
            created_at=at,
            client_message_id=turn,
        )
        session.add(message)
        await session.commit()
    return message


@pytest.fixture
def embedder(monkeypatch: pytest.MonkeyPatch) -> None:
    async def embed(_settings: Any, texts: list[str], **_kw: Any) -> list[list[float]]:
        return [[0.5] * 1536 for _ in texts]

    monkeypatch.setattr("app.gateways.embedding_gateway.embed_many", embed)


@pytest.mark.asyncio
@pytest.mark.usefixtures("embedder")
@pytest.mark.parametrize("empty", [True, False], ids=["backfill", "turn"])
async def test_a_reply_finished_after_the_delete_goes_with_its_question(
    line: _Line, empty: bool
) -> None:
    async with SessionLocal() as session:
        assert await crud.delete_memory(session, line.user_id, line.fact_id)
    late = datetime.now(UTC) + timedelta(seconds=5)
    reply = await _say(line, "assistant", "With asthma, start slowly and carry it.", late)
    asked, answered = line.message.id, reply.id
    if empty:  # the turn after it finds an empty index and reads the last ones too
        asked = (await _say(line, "user", "Which shoes are good for a first run?", late)).id
        answered = (await _say(line, "assistant", "Light ones with some cushioning.", late)).id
    await history_rag.index_turn_messages(
        Settings(),
        user_id=line.user_id,
        chat_id=line.message.chat_id,
        assistant_message_id=answered,
        user_message_id=asked,
        memory_on=lambda _user: True,
    )
    snippets = await _snippets(line.user_id)
    assert not any("asthma" in text for text in snippets)
    assert len(snippets) == (2 if empty else 0)


@pytest.mark.asyncio
async def test_a_delete_drops_the_reply_to_the_words_said_again(line: _Line) -> None:
    later = datetime.now(UTC) - timedelta(seconds=30)
    again = await _say(line, "user", "I have asthma, what about swimming?", later)
    reply = await _say(line, "assistant", "Warm, damp air helps.", later + timedelta(seconds=1))
    rows: list[tuple[UUID, UUID, str, list[tuple[int, str, list[float] | None]]]] = [
        (m.id, m.chat_id, m.role, [(0, m.content, [0.5] * 1536)]) for m in (again, reply)
    ]
    await history_rag._store(Settings(), line.user_id, rows, {})
    async with SessionLocal() as session:
        assert await crud.delete_memory(session, line.user_id, line.fact_id)
    assert await _snippets(line.user_id) == []


@pytest.mark.asyncio
async def test_a_delete_reaches_a_reply_to_words_too_short_to_index(line: _Line) -> None:
    """Such a line has no snippet of its own to be found by, and other lines only hold its
    letters: "I have asthmatic cats" says no asthma of theirs."""
    later = datetime.now(UTC) - timedelta(seconds=30)
    await _say(line, "user", "i have  asthma", later)
    reply = await _say(line, "assistant", "Warm, damp air helps.", later + timedelta(seconds=1))
    await _say(line, "user", "I have asthmatic cats", later + timedelta(seconds=2))
    other = await _say(line, "assistant", "A vet can help them.", later + timedelta(seconds=3))
    rows: list[tuple[UUID, UUID, str, list[tuple[int, str, list[float] | None]]]] = [
        (m.id, m.chat_id, m.role, [(0, m.content, [0.5] * 1536)]) for m in (reply, other)
    ]
    await history_rag._store(Settings(), line.user_id, rows, {})
    async with SessionLocal() as session:
        assert await crud.delete_memory(session, line.user_id, line.fact_id)
    assert await _snippets(line.user_id) == ["A vet can help them."]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("said", "found"),
    [
        ("I\u2019m\u00a0allergic to peanuts!", True),
        ("so, i'm  allergic\nto peanuts", True),
        ("I'm allergic to peanutsauce", False),
        # The words of a file or a scanned photo are not theirs.
        ("Is this right?\n[File: menu.pdf]\nI'm allergic to peanuts", False),
        (with_confirmed_reading(MATH_CAMERA_PROMPT, "I'm allergic to peanuts"), False),
    ],
)
async def test_a_quote_said_again_is_found_as_a_phone_types_it(
    line: _Line, said: str, found: bool
) -> None:
    row = await _say(line, "user", said, datetime.now(UTC))
    async with SessionLocal() as session:
        ids = await history_rag.lines_naming(
            session, line.user_id, [['"I\'m allergic to peanuts."']]
        )
    assert (row.id in ids) is found


@pytest.mark.asyncio
async def test_an_elided_quote_is_found_in_the_line_it_was_copied_from(line: _Line) -> None:
    now = datetime.now(UTC)
    row = await _say(line, "user", "By the way, my wife's name is Hana.", now)
    await _say(line, "user", "My wife loves the sea.", now)
    async with SessionLocal() as session:
        quotes = [["my wife", "is Hana"], ["I have asthma"]]
        found = await history_rag.lines_naming(session, line.user_id, quotes)
        assert set(found) == {row.id, line.message.id}
        # A mark is no word: "nurse" alone names nobody.
        await _say(line, "user", "My sister is a nurse", now)
        assert await history_rag.lines_naming(session, line.user_id, [["nurse :)"]]) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("said_after", [False, True])
async def test_a_turn_said_before_the_forget_is_not_embedded(
    line: _Line, said_after: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    asked = await _say(line, "user", "I'm allergic to peanuts, any swaps?", now)
    reply = await _say(line, "assistant", "Try sunflower seeds.", now + timedelta(seconds=9))
    # The delete lands while the reply is written: the reply goes by its line's time.
    forgot_at = now + timedelta(seconds=-1 if said_after else 5)
    async with SessionLocal() as session:
        await memories_repo.note_manual_edit(session, line.user_id, at=forgot_at)
        await session.commit()
    await history_rag.note_forget(line.user_id, forgot_at)
    embed = AsyncMock(side_effect=lambda _settings, texts, **_kw: [[0.5] * 1536 for _ in texts])
    monkeypatch.setattr("app.modules.conversation.history_rag.embedding_gateway.embed_many", embed)
    stored = await history_rag.index_turn_messages(
        Settings(chat_history_rag_enabled=True),
        user_id=line.user_id,
        chat_id=reply.chat_id,
        assistant_message_id=reply.id,
        memory_on=lambda _user: True,
        user_message_id=asked.id,
    )
    embedded = [text for call in embed.await_args_list for text in call.args[1]]
    assert any("sunflower" in text for text in embedded) is said_after
    assert (stored > 0) is said_after


@pytest.mark.asyncio
@pytest.mark.usefixtures("embedder")
async def test_words_said_again_and_indexed_during_the_delete_go_too(
    line: _Line, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold = history_rag.hold_index_writes

    async def said_again_first(session: Any, user_id: UUID) -> None:
        now = datetime.now(UTC)
        asked = await _say(line, "user", SAID, now)
        reply = await _say(line, "assistant", "Yes, with a slow start.", now)
        await history_rag.index_turn_messages(
            Settings(chat_history_rag_enabled=True),
            user_id=user_id,
            chat_id=reply.chat_id,
            assistant_message_id=reply.id,
            memory_on=lambda _user: True,
            user_message_id=asked.id,
        )
        assert any("slow start" in text for text in await _snippets(user_id))
        await hold(session, user_id)

    monkeypatch.setattr("app.modules.conversation.history_rag.hold_index_writes", said_again_first)
    async with SessionLocal() as session:
        assert await crud.delete_memory(session, line.user_id, line.fact_id)
    assert not any("slow start" in text for text in await _snippets(line.user_id))


@pytest.mark.asyncio
async def test_a_reply_goes_by_its_own_turns_line(line: _Line) -> None:
    """A picture made on another device lands between a question and its reply."""
    now = datetime.now(UTC)
    typed, picture = uuid4(), uuid4()
    asked = await _say(line, "user", SAID, now, typed)
    drawn = await _say(line, "user", "Draw a fox", now + timedelta(seconds=1), picture)
    shown = await _say(line, "assistant", "[picture]", now + timedelta(seconds=2), picture)
    reply = await _say(line, "assistant", "Start slowly.", now + timedelta(seconds=3), typed)
    loose = await _say(line, "assistant", "Another one.", now + timedelta(seconds=4))
    async with SessionLocal() as session:
        said = await messages_repository.said_times(session, [reply, shown, loose])
    assert said == {
        reply.id: asked.created_at,
        shown.id: drawn.created_at,
        loose.id: drawn.created_at,
    }


@pytest.mark.asyncio
@pytest.mark.usefixtures("embedder")
async def test_an_old_jobs_reply_is_not_timed_by_a_later_line(line: _Line) -> None:
    reply = await _say(line, "assistant", "Yes, with a slow start.", line.message.created_at)
    async with SessionLocal() as session:
        assert await crud.delete_memory(session, line.user_id, line.fact_id)
    later = datetime.now(UTC) + timedelta(seconds=1)
    await _say(line, "user", "What should I eat before a long run?", later)
    await history_rag.index_turn_messages(
        Settings(chat_history_rag_enabled=True),
        user_id=line.user_id,
        chat_id=reply.chat_id,
        assistant_message_id=reply.id,
        memory_on=lambda _user: True,
    )
    snippets = await _snippets(line.user_id)
    assert any("long run" in text for text in snippets)
    assert not any("slow start" in text for text in snippets)


@pytest.mark.asyncio
@pytest.mark.usefixtures("embedder")
@pytest.mark.parametrize(("days", "indexed"), [(6, True), (8, False)])
async def test_an_old_answer_regenerated_after_a_forgets_time_expired(
    line: _Line, days: int, indexed: bool
) -> None:
    """With no forget recorded, an edit this week was no forget; an older one may have been."""
    edited = datetime.now(UTC) - timedelta(days=days)
    asked = await _say(line, "user", "Can I run with my asthma?", edited - timedelta(hours=1))
    async with SessionLocal() as session:
        await session.execute(
            update(User).where(User.id == line.user_id).values(memory_edited_at=edited)
        )
        await session.commit()
    reply = await _say(line, "assistant", "Yes, with a slow start.", datetime.now(UTC))
    await history_rag.index_turn_messages(
        Settings(chat_history_rag_enabled=True),
        user_id=line.user_id,
        chat_id=reply.chat_id,
        assistant_message_id=reply.id,
        user_message_id=asked.id,
        memory_on=lambda _user: True,
    )
    assert any("slow start" in text for text in await _snippets(line.user_id)) is indexed


@pytest.mark.asyncio
async def test_clear_all_moves_it_with_no_fact_saved(line: _Line) -> None:
    async with SessionLocal() as session:
        assert await crud.delete_memory(session, line.user_id, line.fact_id)
    before = await history_rag.last_forget(line.user_id)
    async with SessionLocal() as session:
        assert await crud.delete_all_memories(session, line.user_id) == 0
    after = await history_rag.last_forget(line.user_id)
    assert before is not None and after is not None and after > before


@pytest.mark.asyncio
async def test_a_stale_fact_dropped_in_a_users_pass_moves_no_time(line: _Line) -> None:
    write = MemoryFactWrite(
        op="delete", type="fact", text="", confidence=1.0, match_text="User has asthma", stale=True
    )
    await apply_memory_facts(Settings(), user_id=line.user_id, writes=[write], manual_edit=True)
    assert await history_rag.last_forget(line.user_id) is None
    assert await _index(line) == 1


@pytest.mark.asyncio
async def test_a_forget_in_chat_drops_what_was_said_before_it_only(line: _Line) -> None:
    """ "I don't have asthma anymore": the pass that reads it runs after later turns."""
    write = MemoryFactWrite(
        op="delete", type="fact", text="", confidence=1.0, match_text="User has asthma"
    )
    said = line.message.created_at + timedelta(seconds=10)
    await apply_memory_facts(
        Settings(), user_id=line.user_id, writes=[write], manual_edit=True, edited_at=said
    )
    assert await history_rag.last_forget(line.user_id) == said
    assert await _index(line) == 0


@pytest.mark.asyncio
async def test_the_models_own_cleanup_keeps_the_snippets(line: _Line) -> None:
    write = MemoryFactWrite(
        op="delete", type="fact", text="", confidence=1.0, match_text="User has asthma"
    )
    await apply_memory_facts(Settings(), user_id=line.user_id, writes=[write])
    assert await history_rag.last_forget(line.user_id) is None
    assert await _index(line) == 1
