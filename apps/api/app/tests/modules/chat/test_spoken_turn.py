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
from app.modules.chat.prompt.prompt_inject import with_note_in_user_line
from app.modules.chat.prompt_constants.voice import VOICE_TURN_NOTE
from app.modules.chat.transport import spoken_turn

_MODULE = "app.modules.chat.transport.spoken_turn"


async def _run(stream: Any, stop: asyncio.Event | None = None) -> tuple[Any, Any, list[str]]:
    said: list[str] = []

    async def on_token(token: str) -> None:
        said.append(token)

    async def next_answer() -> None:
        if said:
            said.append("<next answer>")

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
            on_retract=lambda: said.append("<taken back>"),
            on_next_answer=next_answer,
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
    assert turn.message_id == "m1" and turn.first_token_at is not None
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


async def test_spoken_turn_says_when_its_text_is_taken_back() -> None:
    async def stream(*args: Any, **kw: Any) -> AsyncIterator[str]:
        await kw["on_status"]("composing")
        yield "I can't check."
        await kw["on_status"]("retract")
        yield "Spain won."

    _turn, _called, said = await _run(stream)
    assert said == ["I can't check.", "<taken back>", "Spain won."]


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
    assert stop.is_set() and turn.first_token_at is not None
    # The stream was run to its end, so its partial reply saves.
    assert finished == [True]


def test_voice_note_rides_in_the_user_line_and_the_kept_prompt_is_untouched() -> None:
    """A system message after the history reached Claude as the system prompt's: Haiku laid
    out 9 of 9 spoken replies with the note there, 0 of 6 with it in the line (2026-12-18)."""
    messages = [
        {"role": "system", "content": "rules"},
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "hi"},
        {"role": "system", "content": "contracts"},
        {"role": "user", "content": "Why?"},
    ]
    placed = with_note_in_user_line(messages, VOICE_TURN_NOTE)
    assert placed[-1] == {"role": "user", "content": f"Why?\n\n[{VOICE_TURN_NOTE}]"}
    assert placed[1] == {"role": "user", "content": "Hi"}
    assert messages[-1] == {"role": "user", "content": "Why?"}
    assert not any(m["role"] == "system" and m["content"] == VOICE_TURN_NOTE for m in placed)


def test_voice_note_after_a_tool_round_still_rides_in_the_user_line() -> None:
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": [{"type": "text", "text": "Why?"}]},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "1"}]},
        {"role": "tool", "content": "results", "tool_call_id": "1"},
    ]
    placed = with_note_in_user_line(messages, VOICE_TURN_NOTE)
    assert placed[0]["content"][-1] == {"type": "text", "text": f"[{VOICE_TURN_NOTE}]"}
    assert placed[1:] == messages[1:]


def test_social_and_voice_guidance_share_one_outbound_note() -> None:
    messages = [{"role": "user", "content": "How are you?"}]
    assert with_note_in_user_line(messages, None, None) is messages
    placed = with_note_in_user_line(messages, "Answer briefly.", VOICE_TURN_NOTE)
    assert placed[0]["content"] == f"How are you?\n\n[Answer briefly. {VOICE_TURN_NOTE}]"
    assert messages[0]["content"] == "How are you?"
