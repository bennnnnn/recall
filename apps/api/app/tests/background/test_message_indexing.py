"""message_index job: parse payload and call chat-history RAG."""

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.background.message_indexing import index_message_job
from app.core.config import Settings
from app.modules.memory.switch import memory_switch_on
from app.tests.fakes import redis_mock
from app.tests.job_fakes import patch_job_enqueue


@pytest.mark.asyncio
async def test_index_message_job_calls_index_turn():
    settings = Settings(chat_history_rag_enabled=True)
    user_id = uuid4()
    chat_id = uuid4()
    assistant_id = uuid4()
    with patch(
        "app.modules.conversation.history_rag.index_turn_messages",
        AsyncMock(return_value=2),
    ) as index:
        await index_message_job(
            settings,
            {
                "user_id": str(user_id),
                "chat_id": str(chat_id),
                "assistant_message_id": str(assistant_id),
            },
        )
    index.assert_awaited_once()
    kwargs = index.await_args.kwargs
    assert kwargs["user_id"] == user_id
    assert kwargs["chat_id"] == chat_id
    assert kwargs["assistant_message_id"] == assistant_id
    # A payload queued before it carried the turn's line: the chat's latest, as before.
    assert kwargs["user_message_id"] is None
    # Memory off indexes nothing: the job hands conversation memory's own switch.
    assert kwargs["memory_on"] is memory_switch_on


@pytest.mark.asyncio
async def test_index_message_job_passes_the_turns_own_line():
    line = uuid4()
    with patch(
        "app.modules.conversation.history_rag.index_turn_messages", AsyncMock(return_value=2)
    ) as index:
        await index_message_job(
            Settings(chat_history_rag_enabled=True),
            {
                "user_id": str(uuid4()),
                "chat_id": str(uuid4()),
                "assistant_message_id": str(uuid4()),
                "user_message_id": str(line),
            },
        )
    assert index.await_args.kwargs["user_message_id"] == line


@pytest.mark.asyncio
async def test_enqueue_post_turn_jobs_includes_message_index():
    from app.modules.chat.post_turn import enqueue_post_turn_jobs
    from app.modules.chat.turn_prep.context import StreamContext

    redis = redis_mock()
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[],
        run_title=False,
        user_message_content="what did we decide last month",
        reserved_tokens=10,
        max_output_tokens=100,
        assistant_message_id=uuid4(),
        user_message_id=uuid4(),
        skip_memory_jobs=False,
        prior_count=4,
    )
    with (
        patch_job_enqueue() as enqueue,
        patch("app.services.quota.global_spend_exceeded", AsyncMock(return_value=False)),
    ):
        await enqueue_post_turn_jobs(
            redis,
            Settings(chat_history_rag_enabled=True, history_compression_enabled=False),
            ctx,
            "We picked the blue couch.",
        )
    job_types = [call.args[1] for call in enqueue.call_args_list]
    assert "message_index" in job_types
    payload = enqueue.call_args_list[job_types.index("message_index")].args[2]
    # The turn's own line rides in the payload: the chat's latest may be a newer turn's.
    assert payload["user_message_id"] == str(ctx.user_message_id)


@pytest.mark.asyncio
async def test_index_message_job_skips_when_disabled_or_bad_payload():
    with patch(
        "app.modules.conversation.history_rag.index_turn_messages",
        AsyncMock(),
    ) as index:
        await index_message_job(Settings(chat_history_rag_enabled=False), {"user_id": "x"})
        await index_message_job(Settings(chat_history_rag_enabled=True), {"user_id": "not-a-uuid"})
    index.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("fading", [True, False])
async def test_the_job_keeps_facts_the_line_says_again_current(fading: bool) -> None:
    """Review of #3012: the user's indexed line moves its fading facts' clock, and only while
    fading is on."""
    from app.background import message_indexing

    user_id, line_id = uuid4(), uuid4()
    confirm = AsyncMock(return_value=1)
    with (
        patch.object(
            message_indexing.chat_history_rag, "index_turn_messages", AsyncMock(return_value=2)
        ),
        patch.object(message_indexing, "confirm_said_again", confirm),
        patch.object(message_indexing, "SessionLocal", MagicMock()),
    ):
        await message_indexing.index_message_job(
            Settings(chat_history_rag_enabled=True, memory_fading_enabled=fading),
            {
                "user_id": str(user_id),
                "chat_id": str(uuid4()),
                "assistant_message_id": str(uuid4()),
                "user_message_id": str(line_id),
            },
        )
    assert confirm.await_count == (1 if fading else 0)
    if fading:
        assert confirm.await_args is not None
        assert confirm.await_args.args[1:3] == (user_id, line_id)
