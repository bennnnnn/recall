"""A reply whose client never got ``done`` is noted for the answer-ready push, over both
transports; one the client got is not (``stream_events.settle_after_transport``).

The transports mark the settled event sent (``TurnOutcome.done_reached_client``): reverting
that marks every reply unseen, and an SSE client gone mid-reply must still be noted, though
its response's own cleanup is cancelled at every await.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect

import app.modules.chat.transport.ws_turn as ws_turn
from app.core.background_tasks import drain_background_tasks
from app.modules.chat.transport import stream_events
from app.modules.chat.transport.sse_stop import SseStop
from app.modules.chat.transport.stream_api import _stream_tokens_sse
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.notifications.engagement_state import unseen_replies_due
from app.tests.modules.chat.test_client_message_sse import (
    _events,
    _request,
    _serve_then_disconnect,
)


def _reply(message_id: str, *, hold: float = 0.0):
    """A turn that streams a word and saves a complete reply as ``message_id``."""

    def factory(outcome: TurnOutcome, *_args: Any) -> AsyncIterator[str]:
        async def turn() -> AsyncIterator[str]:
            outcome.mark_user_message_saved()
            yield "Hello"
            await asyncio.sleep(hold)
            outcome.message_id = message_id
            outcome.completion = "complete"

        return turn()

    return factory


async def _noted(redis: Any) -> list[str]:
    later = datetime.now(UTC) + timedelta(minutes=5)
    return await unseen_replies_due(redis, now=later, wait_seconds=0)


@pytest.mark.asyncio
async def test_sse_done_delivered_notes_nothing(fake_redis) -> None:
    message_id = str(uuid4())
    with patch.object(stream_events, "get_redis_client", return_value=fake_redis):
        events = await _events(
            _stream_tokens_sse(
                chat_id=uuid4(), stream_factory=_reply(message_id), request=_request()
            )
        )
        await drain_background_tasks()
    # Done, then only what follows it: the reply's follow-ups (none here).
    assert [event["type"] for event in events][-2:] == ["done", "related_prompts"]
    assert await _noted(fake_redis) == []


@pytest.mark.asyncio
async def test_sse_client_gone_mid_reply_notes_the_reply(fake_redis) -> None:
    # The phone names its stream: a dropped connection is no Stop, and the reply saves.
    message_id, chat_id = str(uuid4()), uuid4()
    stop = SseStop(fake_redis, uuid4(), chat_id, uuid4())
    with patch.object(stream_events, "get_redis_client", return_value=fake_redis):
        body = _stream_tokens_sse(
            chat_id=chat_id,
            stream_factory=_reply(message_id, hold=0.3),
            request=_request(),
            stop=stop,
        )
        await _serve_then_disconnect(body, after="start")
        await drain_background_tasks()
    assert await _noted(fake_redis) == [message_id]


class _Socket:
    """A socket that takes frames until ``gone_after`` of them, then is closed; the phone
    sends ``frames`` during the turn."""

    def __init__(self, gone_after: int | None = None, frames: list[dict[str, Any]] | None = None):
        self.sent: list[dict[str, Any]] = []
        self.gone_after = gone_after
        self.frames = list(frames or [])

    async def receive_json(self) -> Any:
        if self.frames:
            return self.frames.pop(0)
        await asyncio.Event().wait()

    async def send_json(self, payload: dict[str, Any]) -> None:
        if self.gone_after is not None and len(self.sent) >= self.gone_after:
            raise WebSocketDisconnect(1001)
        self.sent.append(payload)


async def _ws_turn(socket: _Socket, message_id: str) -> None:
    outcome = TurnOutcome()

    async def reply() -> AsyncIterator[str]:
        outcome.mark_user_message_saved()
        yield "Hello"
        await asyncio.sleep(0.05)  # the phone's frames are read meanwhile
        outcome.message_id = message_id
        outcome.completion = "complete"

    left = await asyncio.wait_for(
        ws_turn.stream_over_ws(cast(WebSocket, socket), reply(), asyncio.Event(), outcome),
        timeout=2,
    )
    if isinstance(left, asyncio.Task):
        left.cancel()


@pytest.mark.asyncio
@pytest.mark.parametrize(("gone_after", "noted"), [(None, False), (1, True)])
async def test_ws_notes_a_reply_only_when_done_never_reached_the_client(
    fake_redis, gone_after: int | None, noted: bool
) -> None:
    message_id = str(uuid4())
    socket = _Socket(gone_after)
    with patch.object(stream_events, "get_redis_client", return_value=fake_redis):
        await _ws_turn(socket, message_id)
        await drain_background_tasks()
    assert ("done" in [frame["type"] for frame in socket.sent]) is not noted
    assert await _noted(fake_redis) == ([message_id] if noted else [])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("states", "noted"),
    [
        # Backgrounded while the reply streamed: its done reached a phone nobody looked at.
        (["background"], True),
        # Back before it finished: seen.
        (["background", "active"], False),
    ],
)
async def test_ws_notes_a_reply_that_finished_while_the_app_was_away(
    fake_redis, states: list[str], noted: bool
) -> None:
    message_id = str(uuid4())
    socket = _Socket(frames=[{"type": "app_state", "state": state} for state in states])
    with patch.object(stream_events, "get_redis_client", return_value=fake_redis):
        await _ws_turn(socket, message_id)
        await drain_background_tasks()
    assert "done" in [frame["type"] for frame in socket.sent]
    assert await _noted(fake_redis) == ([message_id] if noted else [])
