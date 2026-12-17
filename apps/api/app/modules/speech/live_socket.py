"""Live talk's socket: ``/ws/live-talk/{chat_id}``, one call from the face's tap to its end.

The phone listens, ends each turn at a short silence and sends the clip; the server answers
it aloud (``live_turn``) and sends the reply's clips back in order. One turn runs at a time.
``interrupt`` stops the voice and the reply at once; a new ``turn`` while one is still
answered is a barge-in, and interrupts it first. The protocol, frame by frame, is in
``docs/LIVE_TALK.md``.

Every turn is checked as it arrives: the account's session, its plan, its consent, the spend
limits and the month's minutes, so a plan that ends mid-call, a spend limit reached or the
minutes running out end the call at the next turn. No provider key, secret or call reaches
the phone: it talks only to this socket (Golden Rule 1).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import logging
import time
from typing import Any
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from redis.asyncio import Redis

from app.core import access_tokens
from app.core.client_ip import client_ip
from app.core.config import Settings, get_settings
from app.core.consent import has_ai_data_consent
from app.core.db import SessionLocal
from app.core.log_context import bound_log_ids
from app.core.rate_limit import allow_request_unless_down
from app.core.redis import get_redis_client
from app.core.spend_counter import bind_spender
from app.core.validation import normalize_locale_code
from app.exceptions import (
    AuthenticationError,
    ConsentRequiredError,
    DomainError,
    RedisUnavailableError,
)
from app.models.orm import User
from app.modules.billing import can_use
from app.modules.chat import spoken_turn_error
from app.modules.conversation import history as chat_history
from app.modules.speech.gates import SpeechRefusedError, require_speech_rate, require_voice_spend_ok
from app.modules.speech.live_turn import (
    LiveCall,
    SpokenReply,
    TurnAsk,
    answer,
    log_timing,
    saved_rows,
    transcribe,
)
from app.modules.speech.schemas import SPEECH_MAX_AUDIO_BYTES, SPEECH_MAX_B64_CHARS
from app.repositories import users as users_repo
from app.services import quota as quota_service

logger = logging.getLogger(__name__)
router = APIRouter(tags=["speech"])

_HANDSHAKES_PER_MINUTE = 30
# A chat turn's failure that leaves nothing for the next turn to do: the call ends.
_ENDS_CALL = frozenset(
    {
        "quota_exceeded",
        "spend_cap",
        "user_spend_cap",
        "voice_spend_cap",
        "consent_required",
        "not_found",
        "unavailable",
        "not_in_plan",
        "live_talk_minutes_used",
        "not_available",
    }
)
# A turn still saving when the socket closes gets this long to finish.
_CLOSE_WAIT_SECONDS = 20.0


def _error(code: str, message: str, *, turn_id: str | None = None) -> dict[str, Any]:
    return {
        "type": "error",
        "turn_id": turn_id,
        "code": code,
        "message": message,
        "ends_call": code in _ENDS_CALL,
    }


async def _send(websocket: WebSocket, lock: asyncio.Lock, payload: dict[str, Any]) -> bool:
    """One frame, never two at once; False once the phone is gone."""
    async with lock:
        try:
            await websocket.send_json(payload)
            return True
        except (WebSocketDisconnect, RuntimeError):
            return False


async def _load_user(user_id: UUID) -> User | None:
    async with SessionLocal() as session:
        return await users_repo.get_by_id(session, user_id)


async def _gate(redis: Redis, settings: Settings, user: User | None) -> tuple[User, int]:
    """Refuse a call or turn the account may not take now; the account and the month's
    seconds left."""
    if not settings.speech_live_talk_enabled or not settings.speech_transcription_enabled:
        raise SpeechRefusedError("Not available", status_code=404, code="not_available")
    if user is None:
        raise AuthenticationError("Unknown user")
    if not can_use(user, "live_talk", settings):
        raise SpeechRefusedError(
            quota_service.LIVE_TALK_NOT_IN_PLAN_MESSAGE, status_code=403, code="not_in_plan"
        )
    if not has_ai_data_consent(user):
        raise SpeechRefusedError(
            str(ConsentRequiredError()), status_code=403, code="consent_required"
        )
    await require_voice_spend_ok(redis, settings)
    cycle = quota_service.live_talk_cycle(user, settings)
    left = await quota_service.live_talk_seconds_left(redis, user.id, cycle)
    if left <= 0:
        raise SpeechRefusedError(
            quota_service.LIVE_TALK_MINUTES_USED_MESSAGE,
            status_code=429,
            code="live_talk_minutes_used",
        )
    return user, left


def _refusal(exc: BaseException, turn_id: str | None = None) -> dict[str, Any]:
    if isinstance(exc, AuthenticationError):
        return _error("unauthorized", "Sign in again.", turn_id=turn_id)
    if isinstance(exc, DomainError):
        return _error(exc.code, exc.message, turn_id=turn_id)
    payload = spoken_turn_error(exc)
    return _error(str(payload.get("code")), str(payload.get("message")), turn_id=turn_id)


def _turn_ask(frame: dict[str, Any]) -> TurnAsk | None:
    """A ``turn`` frame read, or None when it is not one."""
    turn_id = frame.get("turn_id")
    raw = frame.get("audio_base64")
    if not isinstance(turn_id, str) or not 0 < len(turn_id) <= 64 or not isinstance(raw, str):
        return None
    if len(raw) > SPEECH_MAX_B64_CHARS:
        return None
    try:
        audio = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return None
    if not audio or len(audio) > SPEECH_MAX_AUDIO_BYTES:
        return None
    filename = frame.get("filename")
    speech_ms, ended = frame.get("speech_ms"), frame.get("ended_ms_ago")
    return TurnAsk(
        turn_id=turn_id,
        audio=audio,
        filename=filename if isinstance(filename, str) and filename else "turn.m4a",
        speech_ms=speech_ms if isinstance(speech_ms, int) else 0,
        ended_ms_ago=ended if isinstance(ended, int) and 0 <= ended < 60_000 else 0,
    )


class _Call:
    """One open call: its socket, its turn now answered, and how that turn is stopped."""

    def __init__(self, websocket: WebSocket, call: LiveCall, token: str) -> None:
        self.websocket = websocket
        self.call = call
        self.token = token
        self.turn: asyncio.Task[None] | None = None
        self.stop = asyncio.Event()
        self.reply: SpokenReply | None = None
        self.ended = False

    async def interrupt(self) -> None:
        """Stop the turn now answered: its voice at once, its reply as a typed Stop."""
        self.stop.set()
        if self.reply is not None:
            await self.reply.queue.cancel()

    async def take_turn(self, ask: TurnAsk) -> None:
        await self.interrupt()
        self.stop = asyncio.Event()
        self.turn = asyncio.create_task(self._run(ask, self.stop))

    async def _run(self, ask: TurnAsk, stop: asyncio.Event) -> None:
        call = self.call
        with bound_log_ids(chat_id=call.chat_id, turn=ask.turn_id, transport="live_talk"):
            try:
                await access_tokens.check_access(call.redis, self.token, call.settings)
                user, _left = await _gate(call.redis, call.settings, await _load_user(call.user_id))
                await require_speech_rate(
                    call.redis,
                    call.settings,
                    f"speech_live_rl:{call.user_id}",
                    quota_service.LIVE_TALK_RATE_LIMIT_MESSAGE,
                )
                await self._answer(user, ask, stop)
            except Exception as exc:
                logger.info("Live talk turn refused: %s", type(exc).__name__)
                refusal = _refusal(exc, ask.turn_id)
                await call.send(refusal)
                if refusal["ends_call"]:
                    self.ended = True
                    with contextlib.suppress(WebSocketDisconnect, RuntimeError):
                        await self.websocket.close()

    async def _answer(self, user: User, ask: TurnAsk, stop: asyncio.Event) -> None:
        call = self.call
        words, stt_usd = await transcribe(call, ask)
        transcribed_at = time.monotonic()
        if words is None:
            await call.send(
                _error("transcription_failed", "Could not hear that.", turn_id=ask.turn_id)
            )
            return
        if not words.strip():
            await call.send({"type": "no_speech", "turn_id": ask.turn_id})
            return
        await call.send({"type": "transcript", "turn_id": ask.turn_id, "text": words})
        reply = SpokenReply(call, user, ask)
        self.reply = reply
        message_id, first_token_at = await answer(call, ask, words, reply, stop)
        cycle = quota_service.live_talk_cycle(user, call.settings)
        left = await quota_service.charge_live_talk_seconds(
            call.redis, user.id, cycle, ask.speech_seconds() + reply.seconds
        )
        log_timing(
            ask,
            transcribed_at=transcribed_at,
            first_token_at=first_token_at,
            reply=reply,
            stt_usd=stt_usd,
            interrupted=stop.is_set(),
        )
        rows = await saved_rows(call.chat_id, message_id)
        await call.send(
            {
                "type": "turn_end",
                "turn_id": ask.turn_id,
                "interrupted": stop.is_set(),
                "remaining_seconds": left,
                **rows,
            }
        )

    async def close(self) -> None:
        """The call ends: the voice stops at once, the turn's reply still saves."""
        await self.interrupt()
        if self.turn is not None and not self.turn.done():
            try:
                await asyncio.wait_for(asyncio.shield(self.turn), _CLOSE_WAIT_SECONDS)
            except TimeoutError:
                logger.warning("Live talk turn still saving at hang-up; left to finish")
            except asyncio.CancelledError:
                logger.info("Live talk hang-up cancelled while its turn saved")


async def _authenticate(
    websocket: WebSocket, redis: Redis, settings: Settings, chat_id: UUID
) -> tuple[LiveCall, str] | None:
    """The auth frame read and the call allowed; None once the socket is refused."""
    lock = asyncio.Lock()

    async def send(payload: dict[str, Any]) -> bool:
        return await _send(websocket, lock, payload)

    try:
        frame = await asyncio.wait_for(websocket.receive_json(), settings.ws_auth_timeout_seconds)
        token = frame.get("token") if isinstance(frame, dict) else None
        if not isinstance(token, str) or not token.strip():
            await send(_error("missing_token", "Sign in again."))
            return None
        user_id = await access_tokens.verify_access_token(redis, token, settings)
        user, left = await _gate(redis, settings, await _load_user(user_id))
        async with SessionLocal() as session:
            if await chat_history.get_chat(session, chat_id, user_id) is None:
                await send(_error("not_found", "Chat not found."))
                return None
    except WebSocketDisconnect:
        return None
    except TimeoutError:
        await send(_error("auth_timeout", "Sign in again."))
        return None
    except Exception as exc:
        logger.info("Live talk call refused: %s", type(exc).__name__)
        await send(_refusal(exc))
        return None
    bind_spender(user.id, user.plan)
    zone, language, model = (frame.get(key) for key in ("client_timezone", "language", "model"))
    call = LiveCall(
        redis=redis,
        settings=settings,
        user_id=user.id,
        chat_id=chat_id,
        client_timezone=zone if isinstance(zone, str) else None,
        language=normalize_locale_code(language if isinstance(language, str) else user.locale),
        model=model if isinstance(model, str) and model else None,
        send=send,
    )
    cycle = quota_service.live_talk_cycle(user, settings)
    await send(
        {"type": "ready", "remaining_seconds": left, "limit_seconds": cycle.allowance_seconds}
    )
    return call, token


async def _serve(conn: _Call) -> None:
    """Frames until the phone ends the call or leaves."""
    while not conn.ended:
        try:
            frame = await conn.websocket.receive_json()
        except (WebSocketDisconnect, RuntimeError):
            return
        except ValueError:
            await conn.call.send(_error("invalid_frame", "Bad frame."))
            continue
        kind = frame.get("type") if isinstance(frame, dict) else None
        if kind == "turn":
            ask = _turn_ask(frame)
            if ask is None:
                await conn.call.send(_error("invalid_frame", "Bad turn."))
                continue
            await conn.take_turn(ask)
        elif kind == "interrupt":
            await conn.interrupt()
        elif kind == "heard":
            heard = frame.get("first_audio_ms")
            if isinstance(heard, int):
                logger.info(
                    "live_talk_heard turn=%s speech_to_first_audio_heard_ms=%s",
                    str(frame.get("turn_id"))[:64],
                    heard,
                )
        elif kind == "ping":
            await conn.call.send({"type": "pong"})
        elif kind == "end":
            return


@router.websocket("/ws/live-talk/{chat_id}")
async def live_talk_socket(websocket: WebSocket, chat_id: UUID) -> None:
    settings = get_settings()
    redis = get_redis_client()
    try:
        allowed = await allow_request_unless_down(
            redis,
            f"rate:ws:live:{client_ip(websocket, settings)}",
            limit=_HANDSHAKES_PER_MINUTE,
            window_seconds=60,
        )
    except RedisUnavailableError:
        allowed = False
    await websocket.accept()
    if not allowed:
        await websocket.send_json(_error("rate_limited", "Too many calls. Try again soon."))
        await websocket.close(code=1008)
        return
    opened = await _authenticate(websocket, redis, settings, chat_id)
    if opened is None:
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            await websocket.close()
        return
    conn = _Call(websocket, *opened)
    try:
        await _serve(conn)
    finally:
        await conn.close()
        user = await _load_user(conn.call.user_id)
        if user is not None:
            cycle = quota_service.live_talk_cycle(user, settings)
            left = await quota_service.live_talk_seconds_left(redis, user.id, cycle)
            await conn.call.send(
                {
                    "type": "status",
                    "remaining_seconds": left,
                    "limit_seconds": cycle.allowance_seconds,
                }
            )
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            await websocket.close()
