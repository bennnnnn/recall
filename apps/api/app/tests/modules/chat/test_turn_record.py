"""Every turn is saved and followed up as a typed one (code-health audit ARCH-08).

A picture, a photo lookup and a voice turn saved their own rows: the chat stayed where
it was in the drawer, a chat that began with a picture got no title, and voice kept its
own job list, without compression, lesson progress or the spend cap, and indexing a
turn for search with memory off. A live talk turn is now the chat's own turn
(``chat.run_spoken_turn``), saved and followed up as a typed one by the same path.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.background_tasks import drain_background_tasks
from app.core.config import Settings
from app.models.orm import Chat, Message
from app.modules.chat import post_turn, title_turns
from app.modules.chat.turn_prep import StreamContext
from app.modules.conversation import chats_repository as chats_repo
from app.modules.conversation import history, turn_record
from app.repositories import users as users_repo
from app.services import quota as quota_service
from app.tests.fakes import FakeSessionCM, make_user
from app.tests.job_fakes import patch_job_enqueue

_USER = UUID(int=1)
_CHAT = UUID(int=2)
_ASSISTANT = UUID(int=3)
# The row of the line each path saved: its indexing job reads that line.
_LINE = UUID(int=4)
_SAID = "I just moved to Lisbon, remind me to call mom tomorrow"
# A lesson step too: every job has a reason to run.
_REPLY = "Welcome to Lisbon!\n\n### Lesson 2: Fractions\n\n```quiz\n{}\n```"
_SETTINGS = Settings(history_compression_enabled=True, chat_history_rag_enabled=True)


async def _queued(run: Any) -> list[tuple[str, dict[str, str]]]:
    calls: list[tuple[str, dict[str, str]]] = []

    async def enqueue(_redis: object, name: str, payload: dict[str, str], dedupe_key=None):
        calls.append((name, payload))

    with (
        patch_job_enqueue(enqueue),
        patch.object(quota_service, "global_spend_exceeded", AsyncMock(return_value=False)),
    ):
        await run()
        # A later turn's title rule reads the chat off the response's path (``finish_turn``).
        await drain_background_tasks()
    return calls


async def _typed() -> None:
    ctx = StreamContext(
        user_id=_USER,
        chat_id=_CHAT,
        model="free-chat",
        prompt_messages=[],
        run_title=True,
        user_message_content=_SAID,
        reserved_tokens=10,
        max_output_tokens=100,
        user=make_user(id=_USER, memory_enabled=True),
        assistant_message_id=_ASSISTANT,
        user_message_id=_LINE,
    )
    await post_turn.enqueue_post_turn_jobs(AsyncMock(), _SETTINGS, ctx, _REPLY)


async def _picture() -> None:
    # As images.generation and images.search finish a turn that saved the user's message.
    await post_turn.finish_turn(
        AsyncMock(),
        _SETTINGS,
        user=make_user(id=_USER, memory_enabled=True),
        chat_id=_CHAT,
        user_message=_SAID,
        user_message_id=_LINE,
        assistant=MagicMock(id=_ASSISTANT, content=_REPLY),
        prior_count=0,
    )


@pytest.mark.asyncio
async def test_a_picture_queues_a_typed_turns_jobs() -> None:
    typed = await _queued(_typed)
    assert [name for name, _ in typed] == [
        "memory",
        "lesson_progress",
        "topic",
        "compress",
        "message_index",
    ]
    # Same names and payloads; the compress key is unique per enqueue, not compared.
    assert await _queued(_picture) == typed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("title", "earlier", "names_it"),
    [
        # "hi", then "draw a cat": the greeting queued no title, so the picture names the chat.
        (None, [("user", "hi"), ("assistant", "Hi! What can I help with?")], True),
        # An earlier question's own title job names it: the picture asks for none.
        (None, [("user", "Explain entropy"), ("assistant", "Entropy measures disorder.")], False),
        # Titled already (a placeholder takes the retitle path, ``title_placeholder``).
        (
            "Entropy",
            [("user", "Explain entropy"), ("assistant", "Entropy measures disorder.")],
            False,
        ),
    ],
)
async def test_a_picture_after_small_talk_names_the_chat_as_a_typed_turn_would(
    title: str | None, earlier: list[tuple[str, str]], names_it: bool
) -> None:
    """Review of #3201: the picture's turn read only "the chat's first turn", so after "hi"
    the chat stayed untitled until it was opened. It takes a typed turn's rule now
    (``title_turns.first_title_due``) over the rows before its own."""
    rows = [Message(id=uuid4(), role=role, content=text) for role, text in earlier]
    rows += [
        Message(id=_LINE, role="user", content=_SAID),
        Message(id=_ASSISTANT, role="assistant", content=_REPLY),
        Message(id=uuid4(), role="user", content="Explain entropy"),
        Message(id=uuid4(), role="assistant", content="Entropy measures disorder."),
    ]
    reads = AsyncMock(return_value=rows)
    with (
        patch.object(title_turns, "SessionLocal", FakeSessionCM()),
        patch.object(history, "get_chat", AsyncMock(return_value=MagicMock(title=title))),
        patch.object(history, "recent_messages", reads),
    ):
        queued = await _queued(
            lambda: post_turn.finish_turn(
                AsyncMock(),
                _SETTINGS,
                user=make_user(id=_USER, memory_enabled=True),
                chat_id=_CHAT,
                user_message=_SAID,
                user_message_id=_LINE,
                assistant=MagicMock(id=_ASSISTANT, content=_REPLY),
                prior_count=len(earlier),
            )
        )
    assert ("topic" in [name for name, _ in queued]) is names_it
    # A titled chat's rows are never read.
    assert reads.await_count == (0 if title is not None else 1)


@pytest.mark.asyncio
async def test_a_later_pictures_reply_never_waits_on_its_title_read() -> None:
    """The read of the chat (two queries) ran before ``/images/generate`` answered."""
    opened = asyncio.Event()

    async def slow_chat(*_args: Any) -> Any:
        await opened.wait()
        return MagicMock(title="Entropy")

    calls: list[str] = []

    async def enqueue(_redis: object, name: str, _payload: object, dedupe_key=None):
        calls.append(name)

    with (
        patch_job_enqueue(enqueue),
        patch.object(quota_service, "global_spend_exceeded", AsyncMock(return_value=False)),
        patch.object(title_turns, "SessionLocal", FakeSessionCM()),
        patch.object(history, "get_chat", slow_chat),
    ):
        await post_turn.finish_turn(
            AsyncMock(),
            _SETTINGS,
            user=make_user(id=_USER, memory_enabled=True),
            chat_id=_CHAT,
            user_message=_SAID,
            user_message_id=_LINE,
            assistant=MagicMock(id=_ASSISTANT, content=_REPLY),
            prior_count=2,
        )
        assert calls == []
        opened.set()
        await drain_background_tasks()
    assert "memory" in calls and "topic" not in calls


@pytest.mark.asyncio
async def test_a_failed_read_of_the_chat_never_stops_a_pictures_jobs() -> None:
    with (
        patch.object(title_turns, "SessionLocal", FakeSessionCM()),
        patch.object(history, "get_chat", AsyncMock(side_effect=RuntimeError("db down"))),
    ):
        queued = await _queued(
            lambda: post_turn.finish_turn(
                AsyncMock(),
                _SETTINGS,
                user=make_user(id=_USER, memory_enabled=True),
                chat_id=_CHAT,
                user_message=_SAID,
                user_message_id=_LINE,
                assistant=MagicMock(id=_ASSISTANT, content=_REPLY),
                prior_count=2,
            )
        )
    names = [name for name, _ in queued]
    assert "memory" in names and "topic" not in names


@pytest.mark.asyncio
async def test_a_message_saved_for_a_turn_moves_the_chat_up(db_session) -> None:
    user = await users_repo.create(
        db_session,
        email=f"{uuid4()}@example.com",
        name="Picture User",
        avatar_url=None,
        google_sub=str(uuid4()),
    )
    chat = await chats_repo.create(db_session, user_id=user.id, model="free-chat")
    long_ago = datetime.now(UTC) - timedelta(days=3)
    chat.updated_at = long_ago
    await db_session.flush()

    await turn_record.add_turn_message(
        db_session,
        chat_id=chat.id,
        user_id=user.id,
        role="assistant",
        content="[Image: /attachments/x/file]",
        model="image-gen-model",
    )
    await db_session.flush()

    moved = await db_session.scalar(
        select(Chat.updated_at).where(Chat.id == chat.id).execution_options(populate_existing=True)
    )
    assert moved is not None and moved > long_ago + timedelta(days=2)
    assert await history.message_count(db_session, chat.id) == 1
