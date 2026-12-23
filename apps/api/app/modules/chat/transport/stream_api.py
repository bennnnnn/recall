"""HTTP SSE fallback for chat streaming (WebSocket alternative for web/proxy clients)."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import aclosing, suppress
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from redis.asyncio import Redis

from app.core import shutdown
from app.core.background_tasks import create_background_task
from app.core.chat_rate_limit import allow_chat_message
from app.core.config import Settings
from app.core.deps import get_current_user, get_settings_dep
from app.core.log_context import bound_log_ids, new_turn_id
from app.core.log_text import log_safe
from app.core.redis import get_redis_client
from app.exceptions import RateLimitedError, RedisUnavailableError
from app.models.orm import User
from app.models.schemas import ChatMessageRequest, StreamStopRequest
from app.modules.chat.client_message import UNNAMED, ClientMessageClaim, claim_client_message
from app.modules.chat.finalize.finalize_registry import register_inflight_stream
from app.modules.chat.transport import stream_entry
from app.modules.chat.transport.sse_stop import SseStop
from app.modules.chat.transport.stream_events import (
    EXPECTED_TURN_ERRORS,
    TURN_KEEPALIVE_SECONDS,
    StreamEndEvent,
    after_done_events,
    await_settled_turn_event,
    build_duplicate_event,
    build_keepalive_event,
    build_reasoning_event,
    build_start_event,
    build_status_event,
    build_token_event,
    clear_task_cancellation,
    finish_open_stream,
    restarting_payload,
    settle_after_transport,
    settle_when_done,
    turn_error_payload,
)
from app.modules.chat.transport.stream_status import StreamReasoningFn, StreamStatusFn
from app.modules.chat.turn_deps import default_deps
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.conversation.service import producer_context

# What the stream's producer puts for the SSE writer: an event (kind, text, status
# detail, status elapsed ms), or None when done.
_EventQueue = asyncio.Queue[
    tuple[str, str, str | None, int | None] | tuple[str, str, str | None, int | None, bool] | None
]

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chats", tags=["chat-stream"])

_DISCONNECT_POLL_SECONDS = 0.5

_TokenStream = Callable[
    [TurnOutcome, StreamStatusFn, StreamReasoningFn, Callable[[], bool]],
    AsyncIterator[str],
]
# A message's claim on its client_message_id; None when an earlier send took it.
_ClaimMessage = Callable[[], Awaitable[ClientMessageClaim | None]]


async def require_chat_rate_limit(user: User = Depends(get_current_user)) -> Redis:
    """Throttle chat actions per user, then hand back the Redis handle.

    The same check guards all three streaming routes (and ws_api.py's own
    per-message limiter); as a dependency it is declared once instead of
    copy-pasted into every new streaming entry point. Redis down raises
    ``RedisUnavailableError``, answered 503 unavailable, not this 429.
    """
    redis = get_redis_client()
    if not await allow_chat_message(redis, user.id):
        # Coded, as the socket's own limit frame is: the English alone read on the phone
        # as "Couldn't reach the server" after a Regenerate over the limit.
        raise RateLimitedError("Too many chat requests. Try again shortly.", retry_after_seconds=60)
    return redis


def _sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, separators=(',', ':'))}\n\n"


async def _until_done(producer: asyncio.Task[None]) -> None:
    """Wait for the producer without passing this task's cancellation on to it.

    Starlette cancels a disconnected client's response at every await, and
    ``await producer`` forwarded each of those: a second cancel lands in the
    turn's own cleanup (the user row's save, the partial reply).
    """
    await asyncio.wait({producer})


async def _stream_tokens_sse(
    *,
    chat_id: UUID,
    stream_factory: _TokenStream,
    request: Request,
    cancel_event: asyncio.Event | None = None,
    claim_message: _ClaimMessage | None = None,
    user_id: UUID | None = None,
    queue_factory: Callable[[], _EventQueue] = asyncio.Queue,
    stop: SseStop | None = None,
) -> AsyncIterator[str]:
    """The turn's events as SSE lines, every log line inside carrying the turn's ids.

    ``queue_factory`` makes the queue the producer fills; a test passes one that holds a
    token, never by replacing ``asyncio.Queue`` for the whole process.
    """
    with bound_log_ids(chat_id=chat_id, user_id=user_id, turn=new_turn_id(), transport="sse"):
        # Closed with this generator: a client gone at ``start`` settles its claim there.
        async with aclosing(
            _turn_sse_lines(
                chat_id=chat_id,
                stream_factory=stream_factory,
                request=request,
                cancel_event=cancel_event,
                claim_message=claim_message,
                queue_factory=queue_factory,
                stop=stop,
            )
        ) as lines:
            async for line in lines:
                yield line


async def _claim_turn(claim_message: _ClaimMessage | None) -> ClientMessageClaim | str:
    """The turn's claim on its message, or the one SSE line that refuses the turn.

    Claimed once the response is under way, so a request whose client left before it
    began holds no claim; every exit after this settles it.
    """
    if shutdown.stopping():
        # A turn begun now would be stopped before its first token.
        return _sse(restarting_payload(user_message_saved=False))
    try:
        claim = UNNAMED if claim_message is None else await claim_message()
    except RedisUnavailableError as unavailable:
        return _sse(turn_error_payload(unavailable, user_message_saved=False))
    return _sse(build_duplicate_event()) if claim is None else claim


async def _watch_disconnect(
    request: Request,
    cancel_event: asyncio.Event,
    producer: asyncio.Task[None],
    client_gone: Callable[[], Awaitable[None]],
    left: asyncio.Event,
) -> None:
    """Run ``client_gone`` once the client has left while the reply still runs: seen by a
    poll, or at once when the response ends with the reply still running (``left``).

    It runs on its own task: a disconnected response is cancelled at every await, and
    the user's Stop must still be read after that."""
    try:
        while not cancel_event.is_set() and not producer.done():
            if left.is_set() or await request.is_disconnected():
                await client_gone()
                return
            with suppress(TimeoutError):
                await asyncio.wait_for(left.wait(), _DISCONNECT_POLL_SECONDS)
    except asyncio.CancelledError:
        pass


async def _watch_gone(request: Request, gone: asyncio.Event) -> None:
    """The client left while the title is waited for after ``done``: the wait ends. The
    reply's watcher stopped with the reply, so this one reads the connection meanwhile."""
    with suppress(asyncio.CancelledError):
        while not await request.is_disconnected():
            with suppress(TimeoutError):
                await asyncio.wait_for(gone.wait(), _DISCONNECT_POLL_SECONDS)
        gone.set()


async def _after_done_lines(
    outcome: TurnOutcome, request: Request, left: asyncio.Event, cancel_event: asyncio.Event
) -> AsyncGenerator[str]:
    """The frames after ``done`` (the title, the follow-ups), waited for only while the
    client is still here (``_watch_gone``) and no Stop was said."""
    gone = asyncio.Event()
    watch = create_background_task(_watch_gone(request, gone), name="sse_title_wait")
    try:
        async for event in after_done_events(
            outcome,
            title_wanted=lambda: not (gone.is_set() or left.is_set() or cancel_event.is_set()),
        ):
            yield _sse(event)
    finally:
        gone.set()
        watch.cancel()


def _queued_status(event_queue: _EventQueue) -> StreamStatusFn:
    """The turn's status emitter: each status goes on the queue the SSE lines read."""

    async def on_status(
        phase: str,
        detail: str | None = None,
        *,
        elapsed_ms: int | None = None,
        no_emoji: bool = False,
    ) -> None:
        await event_queue.put(("status", phase, detail, elapsed_ms, no_emoji))

    return on_status


def _queued_event(
    kind: str, text: str, detail: str | None, elapsed_ms: int | None, no_emoji: bool = False
) -> dict[str, Any]:
    """One event the producer queued, as the SSE payload the client reads."""
    if kind == "status":
        return build_status_event(text, detail, elapsed_ms=elapsed_ms, no_emoji=no_emoji)
    if kind == "reasoning":
        return build_reasoning_event(text)
    return build_token_event(text)


class _SseTurn:
    """One SSE turn's producer side: the reply streamed onto the queue its SSE lines read,
    and the Stop that a client's leaving (``client_gone``) or a server shutdown runs."""

    def __init__(
        self,
        outcome: TurnOutcome,
        event_queue: _EventQueue,
        cancel_event: asyncio.Event,
        stop: SseStop | None,
    ) -> None:
        self.outcome = outcome
        self.event_queue = event_queue
        self.cancel_event = cancel_event
        self.stop = stop
        self.producer: asyncio.Task[None] | None = None
        self.producer_cancelled = False
        self.on_status = _queued_status(event_queue)

    async def on_reasoning(self, chunk: str) -> None:
        """The model's reasoning, queued as the SSE lines read it."""
        await self.event_queue.put(("reasoning", chunk, None, None))

    def should_cancel(self) -> bool:
        """Whether the user's Stop (or a shutdown) asked the turn to end."""
        return self.cancel_event.is_set()

    def start(self, stream_factory: _TokenStream, claim: ClientMessageClaim) -> asyncio.Task[None]:
        self.producer = asyncio.create_task(
            self.produce_tokens(stream_factory), context=producer_context(claim.identity)
        )
        return self.producer

    async def produce_tokens(self, stream_factory: _TokenStream) -> None:
        """Run the turn's stream, each token onto the queue; None on it once it ends."""
        stream = stream_factory(self.outcome, self.on_status, self.on_reasoning, self.should_cancel)
        try:
            async for token_text in stream:
                if self.should_cancel():
                    break
                await self.event_queue.put(("token", token_text, None, None))
        except asyncio.CancelledError:
            # Cancel often lands in this task, not inside the generator.
            # The generator is then parked at yield and would never save.
            clear_task_cancellation()
            self.cancel_event.set()
        finally:
            await finish_open_stream(stream)
            with suppress(Exception):
                await self.event_queue.put(None)

    def cancel_producer_once(self) -> None:
        """Cancel the producer once it is safe, and only once: a second cancel lands in the
        partial reply's save."""
        producer = self.producer
        if self.producer_cancelled or producer is None or producer.done():
            return
        self.producer_cancelled = True
        self.outcome.stop_when_safe(producer.cancel)

    async def client_gone(self) -> None:
        """The client left: a named stream stops only for its Stop (``sse_stop``), else it
        finishes and saves; an unnamed one (``apps/web``) stops, as it always did."""
        if self.stop is None:
            self.stop_reply()
        elif (asked := await self.stop.wait()) is not None:
            self.outcome.client_shown_chars = asked.shown_chars
            self.stop_reply()
        await self.event_queue.put(None)

    def stop_reply(self) -> None:
        """The user's Stop (``client_gone``); a server shutdown runs the same one."""
        self.cancel_event.set()
        self.cancel_producer_once()


async def _turn_sse_lines(
    *,
    chat_id: UUID,
    stream_factory: _TokenStream,
    request: Request,
    cancel_event: asyncio.Event | None = None,
    claim_message: _ClaimMessage | None = None,
    queue_factory: Callable[[], _EventQueue] = asyncio.Queue,
    stop: SseStop | None = None,
) -> AsyncGenerator[str]:
    outcome = TurnOutcome()
    event_queue = queue_factory()
    cancel_event = cancel_event or asyncio.Event()
    claim = await _claim_turn(claim_message)
    if isinstance(claim, str):
        yield claim
        return
    try:
        yield _sse(build_start_event())
    except GeneratorExit:
        # The client left before the turn began: nothing ran.
        claim.settle_after(None, outcome)
        raise

    turn = _SseTurn(outcome, event_queue, cancel_event, stop)
    producer = turn.start(stream_factory, claim)
    if stop is not None:
        producer.add_done_callback(stop.clear_soon)  # a Stop said late is the stream's alone
    register_inflight_stream(chat_id, producer, stop=turn.stop_reply)
    # Kept by the process, not this response: it outlives a dropped client's response.
    left = asyncio.Event()
    disconnect_watcher = create_background_task(
        _watch_disconnect(request, cancel_event, producer, turn.client_gone, left),
        name="sse_disconnect",
    )

    try:
        while True:
            try:
                item = await asyncio.wait_for(event_queue.get(), TURN_KEEPALIVE_SECONDS)
            except TimeoutError:
                yield _sse(build_keepalive_event())
                continue
            if item is None:
                break
            yield _sse(_queued_event(*item))

        if cancel_event.is_set():
            # A Stop already cancelled the producer. A second cancel
            # lands in the partial-reply save and drops the text.
            await _until_done(producer)
            if not shutdown.stopping():
                return
            # The server stopped the turn; the client is still here to be told.
            if outcome.message_id is None:
                yield _sse(restarting_payload(user_message_saved=outcome.user_message_saved))
                return

        await _until_done(producer)
        if producer.cancelled():
            return
        if (exc := producer.exception()) is not None:
            raise exc

        yield _sse(StreamEndEvent.from_outcome(outcome).model_dump())
        commit, settled = await await_settled_turn_event(outcome, title_follows=True)
        yield _sse(settled)
        if not outcome.done_reached_client(commit):
            return
        async with aclosing(_after_done_lines(outcome, request, left, cancel_event)) as lines:
            async for line in lines:
                yield line
    except Exception as exc:
        if not isinstance(exc, EXPECTED_TURN_ERRORS):
            logger.exception("SSE chat stream failed chat_id=%s", log_safe(chat_id))
        yield _sse(turn_error_payload(exc, user_message_saved=outcome.user_message_saved))
    finally:
        # The request task is cancelled when the client drops the socket. That
        # pending cancel would abort the reply's save on the next await. A drop
        # never stops the producer: the reply runs on and saves, and the watcher
        # stops it only for the user's Stop (``client_gone``).
        clear_task_cancellation()
        if not producer.done():
            left.set()  # the response ended first: the watcher reads the user's Stop now
        # Settled off this task once the producer is done (the claim, and the unseen-reply
        # note): a disconnected client's response is cancelled again at every await below.
        claim.settle_after(producer, outcome)
        settle_when_done(producer, outcome)
        if not producer.done():
            with suppress(asyncio.CancelledError):
                await _until_done(producer)
        # M10: a transport that failed mid-stream (client disconnect, proxy drop) never ran
        # the success-path finalize await above: the commit persisting the assistant row
        # would be orphaned. Await it here too (bounded; the shield inside
        # await_finalize_commit never cancels the commit task).
        await settle_after_transport(outcome, note=False)
        if producer.done() and not disconnect_watcher.done():
            disconnect_watcher.cancel()
            with suppress(asyncio.CancelledError):
                await disconnect_watcher


def _stream_stop(
    redis: Redis, user_id: UUID, chat_id: UUID, stream_id: UUID | None
) -> SseStop | None:
    """The Stop key of a stream its client named; a stream with no name stops when its
    client leaves (``client_gone``)."""
    return None if stream_id is None else SseStop(redis, user_id, chat_id, stream_id)


def _sse_response(body: AsyncIterator[str]) -> StreamingResponse:
    return StreamingResponse(
        body,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _client_geo(body: ChatMessageRequest) -> dict[str, Any]:
    return {
        "client_timezone": body.client_timezone,
        "client_location": body.client_location,
        "client_latitude": body.client_latitude,
        "client_longitude": body.client_longitude,
    }


@router.post("/{chat_id}/messages/stream")
async def stream_message_sse(
    chat_id: UUID,
    body: ChatMessageRequest,
    request: Request,
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(require_chat_rate_limit),
) -> StreamingResponse:
    def message_turn(
        outcome: TurnOutcome,
        on_status: StreamStatusFn,
        on_reasoning: StreamReasoningFn,
        should_cancel: Callable[[], bool],
    ) -> AsyncIterator[str]:
        # A Stop waits for the message's row (``TurnOutcome.hold_stops``).
        outcome.hold_stops()
        return stream_entry.stream_chat_response(
            default_deps(),
            redis,
            settings,
            user_id=user.id,
            chat_id=chat_id,
            content=body.content,
            model_alias=body.model,
            attachment_ids=body.attachment_ids or None,
            should_cancel=should_cancel,
            outcome=outcome,
            on_status=on_status,
            on_reasoning=on_reasoning,
            user=user,
            **_client_geo(body),
        )

    return _sse_response(
        _stream_tokens_sse(
            chat_id=chat_id,
            request=request,
            claim_message=lambda: claim_client_message(
                redis, user_id=user.id, chat_id=chat_id, client_message_id=body.client_message_id
            ),
            user_id=user.id,
            stream_factory=message_turn,
            stop=_stream_stop(redis, user.id, chat_id, body.stream_id),
        )
    )


@router.post("/{chat_id}/regenerate/stream")
async def stream_regenerate_sse(
    chat_id: UUID,
    body: ChatMessageRequest,
    request: Request,
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(require_chat_rate_limit),
) -> StreamingResponse:
    return _sse_response(
        _stream_tokens_sse(
            chat_id=chat_id,
            request=request,
            user_id=user.id,
            stop=_stream_stop(redis, user.id, chat_id, body.stream_id),
            stream_factory=lambda outcome, on_status, on_reasoning, should_cancel: (
                stream_entry.stream_regenerate_response(
                    default_deps(),
                    redis,
                    settings,
                    user_id=user.id,
                    chat_id=chat_id,
                    model_alias=body.model,
                    should_cancel=should_cancel,
                    outcome=outcome,
                    on_status=on_status,
                    on_reasoning=on_reasoning,
                    **_client_geo(body),
                )
            ),
        )
    )


@router.post("/{chat_id}/stream/stop", status_code=204)
async def stop_stream_sse(
    chat_id: UUID,
    body: StreamStopRequest,
    user: User = Depends(get_current_user),
) -> None:
    """The user's Stop for the reply streaming over SSE in their chat (``sse_stop``).

    The phone says it just before it closes the stream: a stream that closes with no Stop
    said finishes and saves its reply. Only the user's own chat's stream reads it."""
    await SseStop(get_redis_client(), user.id, chat_id, body.stream_id).ask(body.shown_chars)
