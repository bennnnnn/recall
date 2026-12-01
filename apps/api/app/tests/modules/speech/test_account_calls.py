"""A deleted account's live calls are hung up before its sweep purges what ends them.

The sweep drops every key and job naming the user, the call ids and the hang-up jobs among
them, and the deleted account's phone has no session left to end a call: a call open at the
delete ran on until OpenAI's own limit (pre-launch review H11, 2026-11-28).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import fakeredis.aioredis
import pytest

from app.core.config import Settings
from app.exceptions import OpenCallsUnconfirmedError
from app.modules.account import lifecycle
from app.modules.speech import account_calls
from app.modules.speech.account_calls import hang_up_account_calls
from app.tests.fakes import FakeSessionCM, fake_session

_SETTINGS = Settings(openai_api_key="sk-test")
_GATEWAY = "app.modules.speech.live_call.openai_speech_gateway.hangup_realtime_call"


async def _open_calls(redis: Any, user_id: Any, other: Any) -> None:
    await redis.set(f"livetalk_call:{user_id}:sess-a", "rtc_talk")
    await redis.set(f"livetalk_secret:{user_id}:sess-b", "ek_unused")
    await redis.set(f"dictation_call:{user_id}:take-1", "rtc_take")
    # Another account's call is never touched.
    await redis.set(f"livetalk_call:{other}:sess-z", "rtc_other")


@pytest.mark.asyncio
async def test_every_open_call_of_the_account_is_hung_up() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user_id, other = uuid4(), uuid4()
    await _open_calls(redis, user_id, other)
    hang_up = AsyncMock(return_value="ended")
    with patch(_GATEWAY, hang_up):
        await hang_up_account_calls(redis, _SETTINGS, user_id)
    assert sorted(call.args[1] for call in hang_up.await_args_list) == ["rtc_take", "rtc_talk"]
    assert await redis.get(f"livetalk_call:{user_id}:sess-a") is None
    assert await redis.get(f"dictation_call:{user_id}:take-1") is None
    assert await redis.get(f"livetalk_call:{other}:sess-z") == "rtc_other"


@pytest.mark.asyncio
async def test_an_unconfirmed_hang_up_raises_and_keeps_the_call_for_the_retry() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user_id = uuid4()
    await redis.set(f"livetalk_call:{user_id}:sess-a", "rtc_talk")
    with (
        patch(_GATEWAY, AsyncMock(return_value="failed")),
        pytest.raises(OpenCallsUnconfirmedError) as unconfirmed,
    ):
        await hang_up_account_calls(redis, _SETTINGS, user_id)
    assert await redis.get(f"livetalk_call:{user_id}:sess-a") == "rtc_talk"
    assert unconfirmed.value.keys == (f"livetalk_call:{user_id}:sess-a",)
    assert unconfirmed.value.job_types == {"live_talk_hangup", "dictation_hangup"}


@pytest.mark.asyncio
async def test_an_account_with_no_call_open_asks_openai_nothing() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    hang_up = AsyncMock(return_value="ended")
    with patch(_GATEWAY, hang_up):
        await hang_up_account_calls(redis, _SETTINGS, uuid4())
    hang_up.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_sweep_hangs_up_before_it_purges_anything() -> None:
    order: list[str] = []

    def step(name: str) -> AsyncMock:
        return AsyncMock(side_effect=lambda *_a, **_k: order.append(name))

    session = fake_session()
    with (
        patch.object(lifecycle, "SessionLocal", lambda: FakeSessionCM(session)),
        patch.object(lifecycle.users_repo, "get_by_id", AsyncMock(return_value=None)),
        patch.object(lifecycle.tokens_service, "purge_user_sessions", step("sessions")),
        patch.object(lifecycle.chats_service, "forget_follow_up_questions", step("follow_ups")),
        patch.object(lifecycle, "purge_user_redis_keys", step("redis_keys")),
        patch.object(lifecycle, "purge_user_jobs", step("jobs")),
        patch.object(lifecycle.attachments_service, "sweep_account_storage", step("files")),
    ):
        await lifecycle.sweep_deleted_account(
            _SETTINGS, AsyncMock(), uuid4(), [], hang_up_calls=step("hang_up")
        )
    assert order == ["hang_up", "sessions", "follow_ups", "redis_keys", "jobs", "files"]


@pytest.mark.asyncio
async def test_a_sweep_whose_hang_up_is_unconfirmed_still_purges_and_keeps_the_call() -> None:
    """OpenAI refusing a hang-up never keeps a deleted account's data: everything is purged
    but the key that finds the call and the jobs that hang it up, and the sweep retries."""
    session = fake_session()
    user_id = uuid4()
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    call_key = f"livetalk_call:{user_id}:sess-a"
    await redis.set(call_key, "rtc_talk")
    await redis.set(f"memory_block:{user_id}", "secret facts")
    jobs = AsyncMock()
    unconfirmed = OpenCallsUnconfirmedError((call_key,), frozenset({"live_talk_hangup"}))
    with (
        patch.object(lifecycle, "SessionLocal", lambda: FakeSessionCM(session)),
        patch.object(lifecycle.users_repo, "get_by_id", AsyncMock(return_value=None)),
        patch.object(lifecycle.tokens_service, "purge_user_sessions", AsyncMock()),
        patch.object(lifecycle, "purge_user_jobs", jobs),
        patch.object(lifecycle.attachments_service, "sweep_account_storage", AsyncMock()) as files,
        pytest.raises(OpenCallsUnconfirmedError),
    ):
        await lifecycle.sweep_deleted_account(
            _SETTINGS, redis, user_id, [], hang_up_calls=AsyncMock(side_effect=unconfirmed)
        )
    assert await redis.get(call_key) == "rtc_talk"
    assert await redis.get(f"memory_block:{user_id}") is None
    assert jobs.await_args is not None
    assert "live_talk_hangup" in jobs.await_args.kwargs["keep_types"]
    files.assert_awaited_once()


@pytest.mark.asyncio
async def test_the_sweep_of_an_account_still_there_hangs_up_nothing() -> None:
    """A backstop of a delete that rolled back leaves a live account's call alone."""
    from app.core.jobs import JobSkipped

    session = fake_session()
    hang_up = AsyncMock()
    with (
        patch.object(lifecycle, "SessionLocal", lambda: FakeSessionCM(session)),
        patch.object(lifecycle.users_repo, "get_by_id", AsyncMock(return_value=object())),
        pytest.raises(JobSkipped),
    ):
        await lifecycle.sweep_deleted_account(
            _SETTINGS, AsyncMock(), uuid4(), [], hang_up_calls=hang_up
        )
    hang_up.assert_not_awaited()


def test_the_worker_sweep_hangs_up_with_speech_s_own_function() -> None:
    from app.background import handlers

    with patch.object(lifecycle, "sweep_deleted_account", AsyncMock()) as sweep:
        import asyncio

        user_id = uuid4()
        with patch.object(handlers, "get_redis_client", return_value=AsyncMock()):
            asyncio.run(handlers._handle_storage_sweep(_SETTINGS, {"user_id": str(user_id)}))
    assert sweep.await_args is not None
    assert sweep.await_args.kwargs["hang_up_calls"] is account_calls.hang_up_account_calls
