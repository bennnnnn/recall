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
from functools import partial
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
from app.modules.speech.live_early import EarlySpeech, Words
from app.modules.speech.live_listen import (
    Listener,
    close_listener,
    listen_available,
    open_listener,
)
from app.modules.speech.live_talk import live_talk_available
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
        # The call's token expired or was signed out: no later turn could pass.
        "unauthorized",
        # Nobody spoke for ``_IDLE_SECONDS``: the phone closes it quietly, as a hang-up.
        "idle",
    }
)
# A call with no turn this long ends. A sign-out is remembered for one token lifetime (an
# hour), so a call silent past it would take turns again (Claude on #3111), and the call's
# transcriber bills by the minute while it listens to nothing.
_IDLE_SECONDS = 600.0
# A turn still saving when the socket closes gets this long to finish.
_CLOSE_WAIT_SECONDS = 20.0
# A barge-in's turn waits this long at most for the stopped turn before it to save.
_BARGE_IN_WAIT_SECONDS = 10.0
# A text turn's words (the call's transcriber's), and the phone's WebRTC offer, at most.
_MAX_TURN_TEXT = 4_000
# A clip's quiet before its speech: the phone starts a listen over after 40 s of no speech
# (``liveVad``'s ``NOISY_RESTART_MS``), so an honest lead is about that at most. A longer one
# (a stalled timer) is held to it rather than dropped: dropped, the whole lead was charged as
# speech (review of #3198); any phone may already claim just under it.
_MAX_LEAD_MS = 41_000
# The chat's last lines, read as the call opens: is Amharic spoken here (``LiveCall.note``).
_LINES_READ = 8
_MAX_SDP_CHARS = 20_000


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
    if not live_talk_available(settings):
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
    # The spend gates read this user's plan and ceiling (Pro runs past Free's cap).
    bind_spender(user.id, user.plan)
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


def _turn_ask(frame: dict[str, Any], early: EarlySpeech | None = None) -> TurnAsk | None:
    """A ``turn`` frame read, or None when it is not one: a recorded clip
    (``audio_base64``), the utterance sent as it was said (``early``), or the words
    the call's transcriber wrote (``text``)."""
    turn_id = frame.get("turn_id")
    if not isinstance(turn_id, str) or not 0 < len(turn_id) <= 64:
        return None
    raw_ms, raw_ago = frame.get("speech_ms"), frame.get("ended_ms_ago")
    speech_ms = raw_ms if isinstance(raw_ms, int) else 0
    ended_ms_ago = raw_ago if isinstance(raw_ago, int) and 0 <= raw_ago < 60_000 else 0
    text = frame.get("text")
    if isinstance(text, str):
        if len(text) > _MAX_TURN_TEXT:
            return None
        return TurnAsk(
            turn_id=turn_id,
            audio=b"",
            filename="",
            speech_ms=speech_ms,
            ended_ms_ago=ended_ms_ago,
            text=text,
        )
    raw_lead = frame.get("lead_ms")
    lead_ms = min(raw_lead, _MAX_LEAD_MS) if isinstance(raw_lead, int) and raw_lead >= 0 else 0
    early_id = frame.get("early")
    if isinstance(early_id, str):
        said = early.finish(early_id) if early is not None else None
        if said is None:
            return None
        return TurnAsk(
            turn_id=turn_id,
            audio=said.clip,
            filename="turn.wav",
            speech_ms=speech_ms,
            ended_ms_ago=ended_ms_ago,
            lead_ms=lead_ms,
            early_words=said.words,
            clip_seconds=said.seconds,
        )
    raw = frame.get("audio_base64")
    if not isinstance(raw, str) or len(raw) > SPEECH_MAX_B64_CHARS:
        return None
    try:
        audio = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return None
    if not audio or len(audio) > SPEECH_MAX_AUDIO_BYTES:
        return None
    filename = frame.get("filename")
    return TurnAsk(
        turn_id=turn_id,
        audio=audio,
        filename=filename if isinstance(filename, str) and filename else "turn.m4a",
        speech_ms=speech_ms,
        ended_ms_ago=ended_ms_ago,
        lead_ms=lead_ms,
    )


class _Call:
    """One open call: its socket, its turn now answered, how that turn is stopped, and the
    call's transcriber (``live_listen``) when the phone opened one."""

    def __init__(self, websocket: WebSocket, call: LiveCall, token: str) -> None:
        self.websocket = websocket
        self.call = call
        self.token = token
        self.turn: asyncio.Task[None] | None = None
        self.stop = asyncio.Event()
        self.reply: SpokenReply | None = None
        self.ended = False
        self.listener: Listener | None = None
        self.early = EarlySpeech(self._early_words, self._show_words)
        # The utterance whose place in the rate was taken: its later pauses take no other.
        self.early_counted = 0
        self.listening: asyncio.Task[None] | None = None
        # When the last turn came (or the call opened): a text turn spoke no longer than this.
        self.last_turn_at = time.monotonic()

    async def _allowed(self) -> tuple[User, int]:
        """The account may speak now; it and the month's seconds left.

        The token's expiry was checked when the call opened (``_authenticate``); here only
        whether a sign-out or a deletion revoked it since."""
        call = self.call
        await access_tokens.check_access(call.redis, self.token, call.settings, expired_ok=True)
        return await _gate(call.redis, call.settings, await _load_user(call.user_id))

    async def _early_words(self, number: int, clip: bytes) -> Words:
        """The words of an utterance not yet over, asked for only where its turn could be."""
        call = self.call
        await self._allowed()
        if number != self.early_counted:
            await require_speech_rate(
                call.redis,
                call.settings,
                f"speech_early_rl:{call.user_id}",
                quota_service.LIVE_TALK_RATE_LIMIT_MESSAGE,
            )
            self.early_counted = number
        with bound_log_ids(chat_id=call.chat_id, transport="live_talk"):
            return await transcribe(
                call,
                TurnAsk(turn_id="", audio=clip, filename="turn.wav", speech_ms=0, ended_ms_ago=0),
            )

    async def _show_words(self, early_id: str, text: str) -> None:
        await self.call.send({"type": "words", "id": early_id, "text": text})

    def heard(self, turn_id: str, first_audio_ms: int) -> None:
        """The phone began playing ``turn_id``'s reply: its voice is counted from then."""
        logger.info(
            "live_talk_heard turn=%s speech_to_first_audio_heard_ms=%s",
            turn_id[:64],
            first_audio_ms,
        )
        if self.reply is not None and self.reply.turn_id == turn_id:
            self.reply.heard(first_audio_ms)

    async def interrupt(self) -> None:
        """Stop the turn now answered: its voice at once, its reply as a typed Stop."""
        self.stop.set()
        if self.reply is not None:
            await self.reply.cut()

    async def take_turn(self, ask: TurnAsk) -> None:
        if ask.text is not None and self.listener is None:
            # Only the call's own transcriber writes a turn's words.
            await self.call.send(_error("invalid_frame", "Bad turn.", turn_id=ask.turn_id))
            return
        ask.max_speech_seconds = ask.received_at - self.last_turn_at + 1
        self.last_turn_at = ask.received_at
        await self.interrupt()
        self.stop = asyncio.Event()
        # A barge-in: the new turn starts once the old one has stopped and saved, so its
        # line lands after the old reply and the two never share the chat's turn.
        self.turn = asyncio.create_task(self._run(ask, self.stop, after=self.turn))

    async def _run(
        self, ask: TurnAsk, stop: asyncio.Event, after: asyncio.Task[None] | None = None
    ) -> None:
        call = self.call
        if after is not None and not after.done():
            # ``wait`` neither raises the old turn's own end nor cancels it.
            _done, slow = await asyncio.wait({after}, timeout=_BARGE_IN_WAIT_SECONDS)
            if slow:
                logger.warning("Live talk barge-in: the turn before was still saving")
        with bound_log_ids(chat_id=call.chat_id, turn=ask.turn_id, transport="live_talk"):
            try:
                user, left = await self._allowed()
                await require_speech_rate(
                    call.redis,
                    call.settings,
                    f"speech_live_rl:{call.user_id}",
                    quota_service.LIVE_TALK_RATE_LIMIT_MESSAGE,
                )
                await self._answer(user, ask, stop, left)
            except Exception as exc:
                logger.info("Live talk turn refused: %s", type(exc).__name__)
                refusal = _refusal(exc, ask.turn_id)
                await call.send(refusal)
                if refusal["ends_call"]:
                    self.ended = True
                    with contextlib.suppress(WebSocketDisconnect, RuntimeError):
                        await self.websocket.close()

    async def _answer(self, user: User, ask: TurnAsk, stop: asyncio.Event, left: int) -> None:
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
        speech = ask.speech_seconds(words)
        if speech >= left:
            # Saying it used the month's minutes up: nothing is answered past them.
            await _charge(call, user, left)
            raise SpeechRefusedError(
                quota_service.LIVE_TALK_MINUTES_USED_MESSAGE,
                status_code=429,
                code="live_talk_minutes_used",
            )
        await call.send({"type": "transcript", "turn_id": ask.turn_id, "text": words})
        # The reply stops where the minutes do, as a typed Stop (``SpokenReply.over``).
        reply = SpokenReply(
            call, user, ask, budget_seconds=left - speech, on_over=stop.set, heard=words
        )
        self.reply = reply
        try:
            turn = await answer(call, ask, words, reply, stop)
        finally:
            # What was said and spoken is charged, the turn finished or failed; a cut after
            # this gives back the voice that never played (``SpokenReply.cut``).
            voice = min(left - speech, reply.spoken_seconds)
            remaining = await _charge(call, user, speech + voice)
            await reply.charged(voice, partial(_refund, call, user))
        log_timing(
            ask,
            transcribed_at=transcribed_at,
            first_token_at=turn.first_token_at,
            reply=reply,
            speech_s=speech,
            stt_usd=stt_usd,
            interrupted=stop.is_set(),
        )
        rows = await saved_rows(
            call.chat_id, turn.message_id, words=words, user_saved=turn.user_saved
        )
        if rows["assistant_message"]:
            call.note("assistant", rows["assistant_message"]["content"])
        await call.send(
            {
                "type": "turn_end",
                "turn_id": ask.turn_id,
                "interrupted": stop.is_set(),
                "remaining_seconds": 0 if reply.over else remaining,
                # The voice stopped before the reply's end: the phone says the rest is written.
                "voice_cut_short": reply.cut_short,
                **rows,
            }
        )

    def open_listen(self, frame: dict[str, Any]) -> None:
        """The phone's offer for the call's transcriber: opened beside the call's turns."""
        sdp = frame.get("sdp")
        if (
            not isinstance(sdp, str)
            or not 0 < len(sdp) <= _MAX_SDP_CHARS
            or self.listening is not None
            or not listen_available(self.call.settings)
        ):
            self.listening = self.listening or asyncio.create_task(self._refuse_listen())
            return
        self.listening = asyncio.create_task(self._open_listen(sdp))

    async def _refuse_listen(self) -> None:
        await self.call.send({"type": "listen_failed"})

    async def _open_listen(self, sdp: str) -> None:
        call = self.call
        try:
            user = await _load_user(call.user_id)
            await _gate(call.redis, call.settings, user)
            opened = await open_listener(
                call.redis,
                call.settings,
                call.user_id,
                offer_sdp=sdp,
                language=call.language,
            )
        except Exception as exc:
            logger.info("Live talk transcriber refused: %s", type(exc).__name__)
            opened = None
        if opened is None:
            await call.send({"type": "listen_failed"})
            return
        self.listener, answer_sdp = opened
        if self.ended or not await call.send({"type": "listen_answer", "sdp": answer_sdp}):
            await self._close_listen()

    async def _close_listen(self) -> None:
        listener, self.listener = self.listener, None
        if listener is not None:
            await close_listener(self.call.redis, self.call.settings, self.call.user_id, listener)

    async def close(self) -> None:
        """The call ends: the voice stops at once, the turn's reply still saves, and the
        call's transcriber is hung up."""
        await self.interrupt()
        if self.listening is not None and not self.listening.done():
            # A transcriber still opening is let finish, so it is hung up rather than left.
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.wait({self.listening}, timeout=_CLOSE_WAIT_SECONDS)
        await self._close_listen()
        if self.turn is not None and not self.turn.done():
            try:
                await asyncio.wait_for(asyncio.shield(self.turn), _CLOSE_WAIT_SECONDS)
            except TimeoutError:
                logger.warning("Live talk turn still saving at hang-up; left to finish")
            except asyncio.CancelledError:
                logger.info("Live talk hang-up cancelled while its turn saved")


async def _charge(call: LiveCall, user: User, seconds: float) -> int:
    """Charge the turn's audio to the month's minutes; the seconds left."""
    cycle = quota_service.live_talk_cycle(user, call.settings)
    return await quota_service.charge_live_talk_seconds(call.redis, user.id, cycle, seconds)


async def _refund(call: LiveCall, user: User, seconds: float) -> None:
    """Give back reply voice charged that never played."""
    cycle = quota_service.live_talk_cycle(user, call.settings)
    await quota_service.refund_live_talk_seconds(call.redis, user.id, cycle, seconds)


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
            lines = await chat_history.recent_messages(session, chat_id, limit=_LINES_READ)
    except WebSocketDisconnect:
        return None
    except TimeoutError:
        await send(_error("auth_timeout", "Sign in again."))
        return None
    except Exception as exc:
        logger.info("Live talk call refused: %s", type(exc).__name__)
        await send(_refusal(exc))
        return None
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
    for line in lines:
        call.note(line.role, line.content)
    cycle = quota_service.live_talk_cycle(user, settings)
    await send(
        {
            "type": "ready",
            "remaining_seconds": left,
            "limit_seconds": cycle.allowance_seconds,
            # Whether the call streams to a transcriber (``listen_offer``); off, the phone
            # sends each utterance's sound here (``live_early.py``) and opens no WebRTC mic at all.
            "live_listen": listen_available(settings),
        }
    )
    return call, token


async def _serve(conn: _Call) -> None:
    """Frames until the phone ends the call or leaves."""
    while not conn.ended:
        try:
            frame = await asyncio.wait_for(conn.websocket.receive_json(), _IDLE_SECONDS)
        except TimeoutError:
            if conn.turn is not None and not conn.turn.done():
                continue  # a reply still being made or spoken is no silence
            await conn.call.send(_error("idle", "The call ended after ten quiet minutes."))
            return
        except (WebSocketDisconnect, RuntimeError):
            return
        except ValueError:
            await conn.call.send(_error("invalid_frame", "Bad frame."))
            continue
        kind = frame.get("type") if isinstance(frame, dict) else None
        if kind == "turn":
            ask = _turn_ask(frame, conn.early)
            if ask is None:
                await conn.call.send(_error("invalid_frame", "Bad turn."))
                continue
            await conn.take_turn(ask)
        elif kind == "early":
            if not conn.early.take(frame):
                await conn.call.send(_error("invalid_frame", "Bad speech."))
        elif kind == "interrupt":
            await conn.interrupt()
        elif kind == "listen_offer":
            conn.open_listen(frame)
        elif kind == "heard":
            heard = frame.get("first_audio_ms")
            if isinstance(heard, int):
                conn.heard(str(frame.get("turn_id")), heard)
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
