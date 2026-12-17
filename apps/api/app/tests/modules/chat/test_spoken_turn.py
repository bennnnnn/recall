"""Live talk's turn is the chat's own (``chat.transport.spoken_turn``): the same stream, told it
is spoken (the voice note), without what a voice cannot say, saved as a typed turn is, and
stopped as a typed Stop stops it."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.core.config import Settings
from app.modules.chat.prompt.prompt_inject import append_after_history
from app.modules.chat.prompt_constants.voice import VOICE_TURN_NOTE
from app.modules.chat.transport import spoken_turn

_MODULE = "app.modules.chat.transport.spoken_turn"


async def _run(stream: Any, stop: asyncio.Event | None = None) -> tuple[Any, Any, list[str]]:
    said: list[str] = []

    async def on_token(token: str) -> None:
        said.append(token)

    entry = patch(f"{_MODULE}.stream_chat_response", side_effect=stream)
    settled = patch(
        f"{_MODULE}.await_settled_turn_event", AsyncMock(return_value=("committed", {}))
    )
    with entry as called, settled:
        turn = await spoken_turn.run_spoken_turn(
            AsyncMock(),
            Settings(),
            user_id=uuid4(),
            chat_id=uuid4(),
            content="Why is the sky blue?",
            model_alias=None,
            client_timezone="UTC",
            on_token=on_token,
            stop=stop or asyncio.Event(),
        )
    return turn, called, said


async def test_spoken_turn_runs_the_chat_turn_aloud_without_what_a_voice_cannot_say() -> None:
    async def stream(*args: Any, **kw: Any) -> AsyncIterator[str]:
        kw["outcome"].message_id = "m1"
        for token in ("Light ", "scatters."):
            yield token

    turn, called, said = await _run(stream)
    assert said == ["Light ", "scatters."]
    assert turn.message_id == "m1" and turn.stopped is False and turn.first_token_at is not None
    kwargs = called.call_args.kwargs
    assert kwargs["content"] == "Why is the sky blue?"
    settings = called.call_args.args[2]
    assert settings.spoken_turn is True
    assert Settings().spoken_turn is False
    assert settings.worked_layout_enabled is False
    assert settings.figure_read_enabled is False
    assert settings.lesson_shape_enabled is False
    # The checked answers stay.
    assert settings.math_tools_enabled == Settings().math_tools_enabled


async def test_spoken_turn_stop_ends_the_reply_and_keeps_what_was_said() -> None:
    stop = asyncio.Event()
    finished: list[bool] = []

    async def stream(*args: Any, **kw: Any) -> AsyncIterator[str]:
        yield "One."
        stop.set()
        try:
            yield " Two."
            yield " Three."
        finally:
            finished.append(True)

    turn, _called, said = await _run(stream, stop)
    assert said == ["One."]
    assert turn.stopped is True
    # The stream was run to its end, so its partial reply saves.
    assert finished == [True]


def test_voice_note_goes_last_beside_the_user_line() -> None:
    messages = [
        {"role": "system", "content": "rules"},
        {"role": "assistant", "content": "hi"},
        {"role": "system", "content": "contracts"},
        {"role": "user", "content": "Why?"},
    ]
    placed = append_after_history(messages, VOICE_TURN_NOTE)
    assert placed[-2] == {"role": "system", "content": VOICE_TURN_NOTE}
    assert placed[-1]["role"] == "user"
