"""Every saved reply's follow-up questions come as one event, even when there are none.

Until that event lands the phone treats the reply as still growing: rows a reader's tap grows
then are the reply's, and the list follows them to the end. With no event for a reply that
had no questions, the phone waited a fixed 12 s, and a quiz's Check tapped in that time
jumped the list (audit 1.5, 2026-12-20)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.modules.chat.transport.stream_events import after_done_events
from app.modules.chat.turn_outcome import TurnOutcome

_NONE = {"type": "related_prompts", "message_id": "reply", "prompts": []}


def _task(result: Any) -> asyncio.Task[Any]:
    async def run() -> Any:
        if isinstance(result, Exception):
            raise result
        return result

    return asyncio.create_task(run())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "related",
    [
        pytest.param(lambda: None, id="none scheduled (suggestions off, a cut-off reply)"),
        pytest.param(lambda: _task(None), id="the model found none"),
        pytest.param(lambda: _task(RuntimeError("down")), id="the follow-up call failed"),
    ],
)
async def test_a_saved_reply_with_no_follow_ups_says_so(related: Any) -> None:
    outcome = TurnOutcome(message_id="reply", related_task=related())
    assert [event async for event in after_done_events(outcome)] == [_NONE]


@pytest.mark.asyncio
async def test_a_saved_reply_with_follow_ups_sends_them_once() -> None:
    landed = {"type": "related_prompts", "message_id": "reply", "prompts": ["Why?"]}
    outcome = TurnOutcome(message_id="reply", related_task=_task(landed))
    assert [event async for event in after_done_events(outcome)] == [landed]


@pytest.mark.asyncio
async def test_a_reply_that_was_not_saved_has_no_follow_ups_event() -> None:
    assert [event async for event in after_done_events(TurnOutcome())] == []


@pytest.mark.asyncio
async def test_the_socket_says_a_reply_with_nothing_after_it_has_no_follow_ups() -> None:
    from unittest.mock import AsyncMock, MagicMock

    from starlette.websockets import WebSocketState

    from app.modules.chat.transport import ws_turn

    socket = MagicMock(client_state=WebSocketState.CONNECTED)
    socket.send_json = AsyncMock()
    ws_turn.schedule_after_done(socket, TurnOutcome(message_id="reply"))
    for _ in range(5):
        await asyncio.sleep(0)
    socket.send_json.assert_awaited_once_with(_NONE)
