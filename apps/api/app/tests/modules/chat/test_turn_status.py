"""A saved pair outlives its Redis claim and only its owner may recover it."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.exceptions import DuplicateMessageError
from app.modules.chat import service, turn_load
from app.modules.chat.client_message import claim_client_message, claim_key
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.conversation import service as conversation
from app.repositories import users


async def test_status_tracks_exact_turn_across_finalize_and_claim_eviction(db_session, fake_redis):
    user = await users.create(
        db_session,
        email=f"{uuid4()}@example.com",
        name="Test",
        avatar_url=None,
        google_sub=str(uuid4()),
    )
    chat = await conversation.create_chat(db_session, user_id=user.id, model="free-chat")
    name = uuid4()
    identity = (user.id, chat.id, name)

    async def status():
        return await service.turn_status(db_session, fake_redis, user, chat.id, name)

    assert (await status()).state == "unknown"
    claim = await claim_client_message(
        fake_redis, user_id=user.id, chat_id=chat.id, client_message_id=name
    )
    assert claim and claim.identity == identity
    assert (await status()).state == "processing"

    async def save(role):
        return await conversation.create_message(
            db_session, user_id=user.id, chat_id=chat.id, role=role, content=role
        )

    async def produce():
        question = await save("user")
        assert (await status()).state == "processing"
        answer = await asyncio.create_task(save("assistant"))
        return [question.id, answer.id]

    ids = await asyncio.create_task(
        produce(), context=conversation.producer_context(claim.identity)
    )
    assert (await save("user")).client_message_id is None
    await fake_redis.delete(claim_key(*identity))
    recovered = await status()
    assert recovered.state == "completed"
    assert [row.id for row in recovered.messages] == ids
    assert all(row.client_message_id == name for row in recovered.messages)
    with pytest.raises(service.ChatsError):
        await service.turn_status(
            db_session, fake_redis, SimpleNamespace(id=uuid4()), chat.id, name
        )
    with pytest.raises(IntegrityError):
        await asyncio.create_task(save("user"), context=conversation.producer_context(identity))
    await db_session.rollback()


async def test_old_name_is_detected_before_model_work_even_outside_history(monkeypatch, fake_redis):
    user, chat, name = uuid4(), uuid4(), uuid4()
    monkeypatch.setattr(turn_load, "wait_for_pending_finalize", AsyncMock())

    async def read(_factory, operation):
        return await operation(None)

    monkeypatch.setattr(turn_load.pool_liveness, "run_read_unit", read)
    saved = AsyncMock(return_value=[SimpleNamespace(client_message_id=name)])
    monkeypatch.setattr(turn_load.history, "client_messages", saved)
    deps = MagicMock()
    deps.messages.list_recent = AsyncMock(return_value=[SimpleNamespace(client_message_id=uuid4())])
    with pytest.raises(DuplicateMessageError):
        await asyncio.create_task(
            turn_load._load_history_after_finalize(
                deps, fake_redis, SimpleNamespace(recent_message_window=1), MagicMock(), chat
            ),
            context=conversation.producer_context((user, chat, name)),
        )
    saved.assert_awaited_once_with(None, user, chat, name)


async def test_failed_save_ends_processing_even_with_a_preassigned_reply_id(
    fake_redis, monkeypatch
):
    user, chat, name = uuid4(), uuid4(), uuid4()
    monkeypatch.setattr(service, "get_chat", AsyncMock())
    monkeypatch.setattr(
        service.conversation_history,
        "client_messages",
        AsyncMock(
            return_value=[
                SimpleNamespace(
                    id=uuid4(),
                    client_message_id=name,
                    role="user",
                    model=None,
                    content="Q",
                    created_at="2026-01-01T10:00:00Z",
                )
            ]
        ),
    )
    claim = await claim_client_message(
        fake_redis, user_id=user, chat_id=chat, client_message_id=name
    )

    async def fail():
        raise RuntimeError("commit failed")

    task = asyncio.create_task(fail())
    assert claim
    await claim.settle(
        TurnOutcome(user_message_saved=True, message_id=str(uuid4()), save_task=task)
    )
    result = await service.turn_status(
        AsyncMock(), fake_redis, SimpleNamespace(id=user), chat, name
    )
    assert result.state == "failed"
