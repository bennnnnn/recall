"""The post-turn jobs: which ones a finished turn enqueues, in ``POST_TURN_JOBS`` order."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest

from app.core import jobs
from app.core.config import Settings
from app.core.jobs import worker
from app.modules.chat import post_turn
from app.modules.chat.turn_prep import StreamContext
from app.tests.job_fakes import patch_job_enqueue

_USER = UUID(int=1)
_CHAT = UUID(int=2)
_ASSISTANT = UUID(int=3)
# A lesson that also confirms a reminder: every job has a reason to run.
_REPLY = "I'll set a reminder for Call mom.\n\n### Lesson 2: Fractions\n\n```quiz\n{}\n```"


def _turn(**overrides: Any) -> StreamContext:
    fields: dict[str, Any] = {
        "user_id": _USER,
        "chat_id": _CHAT,
        "model": "free-chat",
        "prompt_messages": [],
        "run_title": True,
        "user_message_content": "remind me to call mom tomorrow",
        "reserved_tokens": 10,
        "max_output_tokens": 100,
        "user": SimpleNamespace(id=_USER, memory_enabled=True, locale="en"),
        "assistant_message_id": _ASSISTANT,
    }
    fields.update(overrides)
    return StreamContext(**fields)


async def _enqueued(
    ctx: StreamContext,
    *,
    spend_capped: bool = False,
    reply: str = _REPLY,
    payloads: dict[str, dict[str, str]] | None = None,
) -> list[tuple[str, Any]]:
    calls: list[tuple[str, Any]] = []

    async def enqueue(_redis: object, name: str, payload: dict[str, str], dedupe_key=None):
        calls.append((name, dedupe_key))
        if payloads is not None:
            payloads[name] = payload

    settings = Settings(history_compression_enabled=True, chat_history_rag_enabled=True)
    with (
        patch_job_enqueue(enqueue),
        patch(
            "app.modules.chat.post_turn.quota_service.global_spend_exceeded",
            AsyncMock(return_value=spend_capped),
        ),
    ):
        await post_turn.enqueue_post_turn_jobs(AsyncMock(), settings, ctx, reply)
    return calls


@pytest.mark.asyncio
async def test_post_turn_jobs_enqueue_in_declared_order() -> None:
    enqueued = await _enqueued(_turn())
    compress = enqueued[3][1]
    assert compress.startswith(f"compress:{_CHAT}:")
    assert enqueued == [
        ("memory", f"memory:{_ASSISTANT}"),
        ("lesson_progress", f"lesson_progress:{_ASSISTANT}"),
        ("topic", f"topic:{_CHAT}"),
        ("compress", compress),
        # A turn's documents are not here: persist_user_turn queues them when the
        # user's message commits (test_turn_prep_persist.py).
        ("message_index", f"message_index:{_ASSISTANT}"),
    ]


@pytest.mark.asyncio
async def test_a_chat_is_compressed_again_after_its_first_run(fake_redis) -> None:
    # Turn 1's run folds nothing. A fixed key then marked compress done for 24 h, so the
    # later run with messages to fold was acknowledged without running.
    keys = [dict(await _enqueued(_turn()))["compress"] for _ in range(2)]
    runs: list[str] = []

    async def compress(_settings: Settings, _payload: dict[str, Any]) -> None:
        runs.append("ran")

    jobs.register("compress-each-turn", compress)
    await worker._ensure_group(fake_redis)
    for key in keys:
        fields = {"type": "compress-each-turn", "payload": "{}", "dedupe_key": key}
        entry = await fake_redis.xadd(jobs.JOBS_STREAM, fields)
        await worker._process_entries(fake_redis, Settings(), [(entry, fields)])
    assert runs == ["ran", "ran"]


@pytest.mark.asyncio
async def test_post_turn_jobs_under_the_spend_cap_keep_only_lesson_progress() -> None:
    """Lesson progress calls no model; the title does, and waits as the other jobs do."""
    assert [name for name, _key in await _enqueued(_turn(), spend_capped=True)] == [
        "lesson_progress"
    ]


@pytest.mark.asyncio
async def test_post_turn_jobs_key_a_turn_without_an_id_by_its_place() -> None:
    names = dict(await _enqueued(_turn(assistant_message_id=None, prior_count=4)))
    assert names["memory"] == "memory:prior4"
    assert "message_index" not in names


def _lines(count: int, words: int = 8) -> list[SimpleNamespace]:
    """``count`` messages of the chat, the user's line last."""
    roles = ["assistant", "user"] * count
    return [SimpleNamespace(role=role, content="word " * words) for role in roles[-count:]]


@pytest.mark.asyncio
@pytest.mark.parametrize("prior", [0, 2, 10, 17])
async def test_a_turn_in_a_chat_its_window_holds_queues_no_compress_job(prior: int) -> None:
    """The job read the chat (three statements) and its own Redis to fold nothing, every
    turn of every chat shorter than the window."""
    ctx = _turn(prior_count=prior, recent_messages=_lines(prior + 1))
    assert "compress" not in dict(await _enqueued(ctx))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prior", "window"),
    [
        # Older messages than the newest twenty, of a size the turn did not read: the
        # job decides.
        (21, _lines(20)),
        # Long messages pass the fold trigger by tokens, not the count: five of ~5,400
        # tokens pass 24,000.
        (4, _lines(5, words=4000)),
    ],
)
async def test_a_turn_with_messages_out_of_the_window_queues_the_compress_job(
    prior: int, window: list[SimpleNamespace]
) -> None:
    ctx = _turn(prior_count=prior, recent_messages=window)
    assert "compress" in dict(await _enqueued(ctx))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("history_size", "queued"),
    [
        # 40 messages after the summary's edge, short: under the trigger, no fold yet.
        ((40, 6_000), False),
        # The reply takes them past 64 messages, or past 24,000 tokens: the job folds.
        ((64, 6_000), True),
        ((40, 24_000), True),
    ],
)
async def test_the_prompts_history_size_decides_a_long_chats_compress_job(
    history_size: tuple[int, int], queued: bool
) -> None:
    """A chat longer than the readers' window: the prompt carried every message after the
    summary's edge, so the turn knows whether its reply passes the fold trigger."""
    ctx = _turn(prior_count=90, recent_messages=_lines(20), history_size=history_size)
    assert ("compress" in dict(await _enqueued(ctx, reply="Sure."))) is queued


@pytest.mark.asyncio
async def test_a_turn_without_its_window_queues_the_compress_job() -> None:
    """A regenerate's window still holds the reply it replaced; a picture or voice turn
    has none: the job decides, as before."""
    from app.modules.chat.turn_prep import RegenerateBackup

    backup = RegenerateBackup(content="Old reply.", model="free-chat", message_id=_ASSISTANT)
    for ctx in (
        _turn(prior_count=2, recent_messages=_lines(3), regenerate_backup=backup),
        _turn(prior_count=2),
    ):
        assert "compress" in dict(await _enqueued(ctx))


@pytest.mark.asyncio
async def test_a_photo_sent_with_no_words_is_titled_from_its_marker_not_the_reply() -> None:
    """The live turn's message is its words only: a photo sent alone was empty, so the topic
    job read the reply as the user's words and saved its verdict ("No Math Problem Found").
    The job reads the message as its row keeps it, the photo's marker too."""
    from unittest.mock import MagicMock

    from app.gateways import litellm_gateway
    from app.modules.chat import titles
    from app.modules.chat.turn_prep import prepare
    from app.modules.chat.turn_prep.persist import UserTurn
    from app.tests.modules.chat.chat_test_support import prompt_bundle

    marker = f"[Image: /attachments/{UUID(int=9)}/file]"
    turn = UserTurn(
        user_id=_USER,
        chat_id=_CHAT,
        message_id=UUID(int=8),
        content="",
        stored_content=marker,
        attachment_ids=[UUID(int=9)],
        has_image_attachment=True,
        model_alias=None,
        recent_messages=[],
        lesson_active=False,
        user=MagicMock(id=_USER, memory_enabled=True),
        chat=MagicMock(id=_CHAT, title=None),
        model="free-chat",
        prior_count=0,
    )
    bundle = prompt_bundle(lightweight=True, rich_context=False)
    ctx = prepare._stream_context(
        bundle, turn, Settings(), reserved_tokens=10, timing=None, persist=None
    )
    assert ctx.user_message_content == ""
    # The turn's own row: its indexing job reads this line, not the chat's latest.
    assert ctx.user_message_id == turn.message_id

    verdict = "This image doesn't contain a math problem: it's a screenshot of a settings panel."
    payloads: dict[str, dict[str, str]] = {}
    await _enqueued(ctx, reply=verdict, payloads=payloads)
    topic = payloads["topic"]
    assert topic["user_message"] == marker
    assert topic["assistant_message"] == verdict

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    with patch.object(
        litellm_gateway, "complete_text", new_callable=AsyncMock, return_value="Settings screenshot"
    ) as complete:
        await titles.generate_title(settings, topic["user_message"], topic["assistant_message"])
    read = complete.call_args.kwargs["messages"][-1]["content"]
    assert read.startswith(f"User (with a photo): {titles._NO_WORDS}\n")


@pytest.mark.asyncio
async def test_the_title_job_carries_only_what_the_title_reads() -> None:
    """A stored message holds every file's text, up to ten files: the queue carried all of
    it, though the title needs only a bounded excerpt."""
    from app.modules.chat.titles import TITLE_SOURCE_CHARS

    stored = "Summarize these\n\n" + "[File (text/plain)]\n" + "word " * 20_000
    payloads: dict[str, dict[str, str]] = {}
    await _enqueued(_turn(stored_user_message=stored), reply="r" * 20_000, payloads=payloads)
    topic = payloads["topic"]
    assert len(topic["user_message"]) == TITLE_SOURCE_CHARS
    assert topic["user_message"].startswith("Summarize these")
    assert topic["user_message"].endswith("word ")
    assert len(topic["assistant_message"]) == TITLE_SOURCE_CHARS
