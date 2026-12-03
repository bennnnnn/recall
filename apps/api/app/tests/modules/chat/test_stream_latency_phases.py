"""Timing stays complete on failure and separates gateway wait from prep."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.chat.transport import stream_status
from app.modules.chat.transport.stream_accum import StreamAccum
from app.modules.chat.transport.stream_paths import run_llm_token_stream
from app.modules.chat.transport.stream_pipeline import stream_and_finalize
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.turn_timing import TurnTimingTracker
from app.tests.modules.chat.chat_test_support import turn_deps


def _context(timing):
    return StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[{"role": "user", "content": "test"}],
        run_title=False,
        user_message_content="test",
        reserved_tokens=100,
        max_output_tokens=100,
        timing=timing,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [RuntimeError("failed"), asyncio.CancelledError()])
async def test_tool_loop_completion_phase_is_recorded_on_error_or_cancel(error):
    timing = TurnTimingTracker()
    ctx = _context(timing)
    with patch(
        "app.modules.chat.transport.stream_pipeline.run_tool_loop_path",
        AsyncMock(side_effect=error),
    ):
        with pytest.raises(type(error)):
            async for _ in stream_and_finalize(
                MagicMock(),
                AsyncMock(),
                Settings(_env_file=None),
                ctx,
                should_cancel=None,
            ):
                pass
    assert timing._phases_ms["tool_loop_done"] >= timing._phases_ms["tool_loop_start"]
    assert "gateway_request_start" not in timing._phases_ms


@pytest.mark.asyncio
async def test_gateway_interval_starts_after_prep_and_ends_at_first_visible_token(
    monkeypatch, caplog
):
    clock = {"ms": 10.0}
    timing = TurnTimingTracker()
    monkeypatch.setattr(timing, "_elapsed_ms", lambda: clock["ms"])
    timing.mark_prompt_ready()
    ctx = _context(timing)

    async def visible_stream(**_kwargs):
        assert timing._phases_ms["gateway_request_start"] == 100.0
        clock["ms"] = 125.0
        yield "visible"
        clock["ms"] = 150.0
        yield " reply"

    deps = turn_deps(llm=SimpleNamespace(stream_chat_completion=visible_stream))
    clock["ms"] = 100.0  # Quota top-up and tool work happened after prompt_ready.
    with patch("app.services.model_health.record_samples", AsyncMock()):
        tokens = [
            token
            async for token in run_llm_token_stream(
                deps,
                AsyncMock(),
                Settings(_env_file=None),
                ctx,
                usage={},
                should_cancel=None,
                outcome=None,
                on_reasoning=None,
                accum=StreamAccum(),
            )
        ]
    with caplog.at_level("INFO"):
        timing.log_summary(user_id=ctx.user_id, chat_id=ctx.chat_id, model=ctx.model)
    assert tokens == ["visible", " reply"]
    assert "post_prompt_first_token_ms=115.0" in caplog.text
    assert "gateway_to_first_token_ms=25.0" in caplog.text


@pytest.mark.asyncio
async def test_instant_reply_does_not_report_tool_or_gateway_wait():
    timing = TurnTimingTracker()
    ctx = _context(timing)
    ctx.instant_reply = "instant"
    stream = stream_and_finalize(
        MagicMock(), AsyncMock(), Settings(_env_file=None), ctx, should_cancel=None
    )
    assert await anext(stream) == "instant"
    await stream.aclose()
    assert "tool_loop_start" not in timing._phases_ms
    assert "gateway_request_start" not in timing._phases_ms


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("line", "slow", "shown"),
    [
        ("forget that I use React", True, ["preparing"]),
        ("forget that I use React", False, []),
        ("stop mentioning my job", True, ["preparing"]),
        # Any other turn shows no "getting ready", however long its prompt takes.
        ("what should I cook tonight?", True, []),
    ],
)
async def test_a_forget_waiting_on_memory_shows_it_is_getting_ready(line, slow, shown):
    """S7: a forget may wait for the last turn's memory pass to let go of the lock."""
    from app.modules.chat.turn_prep.context import TurnRequest, _waits_on_memory

    async def prompt() -> list[dict[str, str]]:
        if slow:
            await asyncio.sleep(0.1)
        return []

    on_status = AsyncMock()
    request = TurnRequest(
        user_id=uuid4(), chat_id=uuid4(), content=line, model="free-chat",
        client_timezone=None, client_location=None, client_latitude=None,
        client_longitude=None, on_status=on_status,
    )  # fmt: skip
    with patch.object(stream_status, "SLOW_STEP_SECONDS", 0.02):
        assert await _waits_on_memory(request, prompt()) == []
    assert [call.args[0] for call in on_status.await_args_list] == shown
