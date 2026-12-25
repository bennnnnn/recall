"""A chat turn said aloud: live talk's third transport, beside the WebSocket and SSE.

Live talk (``speech.live_socket``) transcribes what the user said and hands the words here.
They run as the chat's own turn (``stream_entry.stream_chat_response``): the same model
choice, memory, history, checked answers, quota and spend as a typed message, saved to the
chat the same way, with its post-turn jobs. The only difference is the voice note beside the
user's line (``prompt_constants.voice``). Each streamed token goes to ``on_token`` (the
sentence splitter and the voice), and the turn's Stop is ``stop``, set when the user
interrupts: the reply so far is saved, as a typed turn's Stop saves it.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from redis.asyncio import Redis

from app.core.config import Settings
from app.modules.chat import turn_deps
from app.modules.chat.transport.stream_entry import stream_chat_response
from app.modules.chat.transport.stream_events import (
    await_settled_turn_event,
    clear_task_cancellation,
    error_payload_for_exception,
    finish_open_stream,
)
from app.modules.chat.transport.stream_status import StreamStatusFn
from app.modules.chat.turn_outcome import TurnOutcome

logger = logging.getLogger(__name__)

OnToken = Callable[[str], Awaitable[None]]
OnRetract = Callable[[], None]
OnNextAnswer = Callable[[], Awaitable[None]]

# What a reply drawn for the screen adds that a voice cannot say: the worked layout's
# Given/Required/Solution form, pictures and charts drawn beside the reply, a painted
# picture or a looked-up photo in place of a reply (the call went silent while one was made,
# and the day's image was spent), and a lesson's title and practice card. Nor what rewrites
# the reply at finalize, after its words were said: a formal reading's value, a cut claim, a
# practice card's key; the saved reply would differ from what was heard. A spoken turn goes
# without them. What is checked before it speaks stays: a solver's checked value is said
# (``speech.sentences``), and the cross-check only takes back a saved card's check.
_UNSPOKEN_FEATURES = (
    "worked_layout_enabled",
    "figure_read_enabled",
    "teaching_figures_enabled",
    "draw_descriptions_enabled",
    "data_charts_enabled",
    "lesson_shape_enabled",
    "image_generation_enabled",
    "image_search_enabled",
    "formal_reader_enabled",
    "math_formal_reader_enabled",
    "claim_check_enabled",
    "quiz_check_enabled",
)


def spoken_settings(settings: Settings) -> Settings:
    """The server's switches for a spoken turn: those it cannot say turned off, and the turn
    marked spoken (``spoken_turn``: its voice note in the user's line, and the fast lane: Auto's
    everyday model, thinking off, for all but a maths, physics or chemistry question)."""
    update: dict[str, bool] = dict.fromkeys(_UNSPOKEN_FEATURES, False)
    update["spoken_turn"] = True
    return settings.model_copy(update=update)


@dataclass(frozen=True)
class SpokenTurn:
    """What the turn left: the saved reply's id (None when nothing saved or the save did not
    land in time), when its first token came (``time.monotonic``; None with no token), and
    whether the user's line saved. Whether the user stopped it is the caller's ``stop``."""

    message_id: str | None
    first_token_at: float | None
    user_saved: bool = False


def spoken_turn_error(exc: BaseException) -> dict[str, Any]:
    """The error frame a failed turn's exception maps to (its code and words)."""
    return error_payload_for_exception(exc)


def _voice_statuses(on_retract: OnRetract, on_next_answer: OnNextAnswer) -> StreamStatusFn:
    """The turn's statuses, of which a voice needs two: the text streamed so far is taken back,
    and the model writes again (its first call too, with nothing said yet)."""

    async def status(
        phase: str,
        detail: str | None = None,
        *,
        elapsed_ms: int | None = None,
        no_emoji: bool = False,
    ) -> None:
        if phase == "retract":
            on_retract()
        elif phase == "composing":
            await on_next_answer()

    return status


async def _consume(stream: Any, on_token: OnToken, stop: asyncio.Event, first: list[float]) -> None:
    try:
        async for token in stream:
            if stop.is_set():
                break
            if not first:
                first.append(time.monotonic())
            await on_token(token)
    except asyncio.CancelledError:
        # The Stop cut a model wait short: fall through so the partial reply is saved.
        clear_task_cancellation()


async def run_spoken_turn(
    redis: Redis,
    settings: Settings,
    *,
    user_id: UUID,
    chat_id: UUID,
    content: str,
    model_alias: str | None,
    client_timezone: str | None,
    on_token: OnToken,
    on_retract: OnRetract,
    on_next_answer: OnNextAnswer,
    stop: asyncio.Event,
) -> SpokenTurn:
    """Run one spoken turn to its save. ``on_retract`` hears that the text streamed so far is
    taken back and another answer follows, ``on_next_answer`` that what follows is an answer of
    its own: the text before a search is no part of the saved reply. Raises what the turn raised before its reply streamed
    (a quota or spend refusal, a model failure); ``spoken_turn_error`` words it."""
    outcome = TurnOutcome()
    # A Stop waits for the message's row, as a typed turn's does (``hold_stops``).
    outcome.hold_stops()
    stream = stream_chat_response(
        turn_deps.default_deps(),
        redis,
        spoken_settings(settings),
        user_id=user_id,
        chat_id=chat_id,
        content=content,
        model_alias=model_alias,
        on_status=_voice_statuses(on_retract, on_next_answer),
        should_cancel=stop.is_set,
        outcome=outcome,
        client_timezone=client_timezone,
    )
    first: list[float] = []
    producer = asyncio.create_task(_consume(stream, on_token, stop, first))

    async def stop_when_asked() -> None:
        await stop.wait()
        outcome.stop_when_safe(producer.cancel)

    watcher = asyncio.create_task(stop_when_asked())
    try:
        await producer
    finally:
        watcher.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watcher
        # A Stop can leave the generator parked at a yield: resume it so the reply saves.
        await finish_open_stream(stream)
    commit, _event = await await_settled_turn_event(outcome)
    # Heard as it was said: no answer-ready push owes it.
    outcome.done_reached_client(commit)
    message_id = outcome.message_id if commit == "committed" else None
    return SpokenTurn(
        message_id=message_id,
        first_token_at=first[0] if first else None,
        user_saved=outcome.user_message_saved,
    )
