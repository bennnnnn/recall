"""What the engagement pushes remember between a turn and a push, in Redis.

Three small records, each best-effort: a lost one costs a push, never a turn or a read.

- An answer nobody saw: a reply that saved after its phone's stream had gone (a dropped
  connection is no Stop: the reply finishes and saves). Chat notes its message id
  (``note_unseen_reply``); the answer-ready cycle sends a push for it a minute later.
- When the phone last read a chat's newest messages (``note_chat_read``): a reply saved
  before that read was seen, and owes no push.
- The last reply's first follow-up question, which the ``follow_up`` nudge offers back.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from redis.asyncio import Redis

logger = logging.getLogger(__name__)

UNSEEN_REPLIES_KEY = "recall:engagement:unseen"
# A reply still unread a day later is old news, not an answer that is ready.
UNSEEN_MAX_AGE_SECONDS = 24 * 60 * 60
# Entries one answer-ready cycle reads at most; the rest wait for the next minute.
UNSEEN_BATCH = 200
_READ_KEY = "recall:engagement:read:{user_id}:{chat_id}"
# When the phone last read any chat: a user reading chats is in the app, not away.
_ACTIVE_KEY = "recall:engagement:active:{user_id}"
_FOLLOW_UP_KEY = "recall:engagement:follow_up:{user_id}"
# As long as the reply's own follow-up questions are kept (chat's related_prompts).
FOLLOW_UP_TTL_SECONDS = 7 * 24 * 60 * 60
# A question longer than this is no question to put back in a composer.
FOLLOW_UP_MAX_CHARS = 500


async def note_unseen_reply(redis: Redis, message_id: str, *, now: datetime) -> None:
    """A reply saved that its phone never got; the answer-ready cycle looks at it later.
    Entries a day old go in the same call: with the cycle off (``engagement_push_enabled``
    or ``push_enabled`` false) nothing else trims the set."""
    stamp = now.timestamp()
    try:
        async with redis.pipeline(transaction=False) as pipe:
            pipe.zadd(UNSEEN_REPLIES_KEY, {message_id: stamp})
            pipe.zremrangebyscore(UNSEEN_REPLIES_KEY, 0, stamp - UNSEEN_MAX_AGE_SECONDS)
            await pipe.execute()
    except Exception:
        logger.warning("Unseen reply not noted", exc_info=True)


async def unseen_replies_due(redis: Redis, *, now: datetime, wait_seconds: float) -> list[str]:
    """The unseen replies noted at least ``wait_seconds`` ago, oldest first; a day-old
    one is forgotten."""
    stamp = now.timestamp()
    try:
        await redis.zremrangebyscore(UNSEEN_REPLIES_KEY, 0, stamp - UNSEEN_MAX_AGE_SECONDS)
        raw = await redis.zrangebyscore(
            UNSEEN_REPLIES_KEY, 0, stamp - wait_seconds, start=0, num=UNSEEN_BATCH
        )
    except Exception:
        logger.warning("Unseen replies unreadable", exc_info=True)
        return []
    return [item.decode() if isinstance(item, bytes) else str(item) for item in raw]


async def defer_unseen_replies(redis: Redis, due_at: dict[str, float]) -> None:
    """Move waiting replies to the score they are due again at; one already forgotten is
    not brought back (``xx``)."""
    if not due_at:
        return
    try:
        await redis.zadd(UNSEEN_REPLIES_KEY, due_at, xx=True)
    except Exception:
        logger.warning("Unseen replies not deferred", exc_info=True)


async def forget_unseen_replies(redis: Redis, message_ids: list[str]) -> None:
    if not message_ids:
        return
    try:
        await redis.zrem(UNSEEN_REPLIES_KEY, *message_ids)
    except Exception:
        logger.warning("Unseen replies not forgotten", exc_info=True)


async def note_chat_read(redis: Redis, user_id: UUID, chat_id: UUID, *, now: datetime) -> None:
    """The phone read the chat's newest messages at ``now``: that chat's replies before it
    were seen, and the user was in the app then (``in_app_at``)."""
    stamp = str(now.timestamp())
    try:
        async with redis.pipeline(transaction=False) as pipe:
            pipe.set(
                _READ_KEY.format(user_id=user_id, chat_id=chat_id),
                stamp,
                ex=UNSEEN_MAX_AGE_SECONDS,
            )
            pipe.set(_ACTIVE_KEY.format(user_id=user_id), stamp, ex=UNSEEN_MAX_AGE_SECONDS)
            await pipe.execute()
    except Exception:
        logger.warning("Chat read not noted", exc_info=True)


async def chat_read_at(redis: Redis, user_id: UUID, chat_id: UUID) -> float | None:
    """When the phone last read the chat's newest messages (epoch seconds), if lately."""
    return await _stamp(redis, _READ_KEY.format(user_id=user_id, chat_id=chat_id))


async def in_app_at(redis: Redis, user_id: UUID) -> float | None:
    """When the phone last read any chat (epoch seconds), if lately: a reply saved before it
    finished while the user was in the app (another chat open), not away."""
    return await _stamp(redis, _ACTIVE_KEY.format(user_id=user_id))


async def _stamp(redis: Redis, key: str) -> float | None:
    try:
        raw = await redis.get(key)
        return float(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None
    except Exception:
        logger.warning("Chat read unreadable", exc_info=True)
        return None


@dataclass(frozen=True, slots=True)
class FollowUp:
    """The first follow-up question under the user's latest reply."""

    chat_id: UUID
    message_id: UUID
    question: str


def follow_up_entry(
    *, user_id: str, chat_id: str, message_id: str, question: str
) -> tuple[str, str] | None:
    """The Redis key and value that keep the latest reply's first follow-up question for the
    ``follow_up`` nudge (``FOLLOW_UP_TTL_SECONDS``); chat writes them in the pipeline that
    keeps the reply's questions, so a turn makes no extra round trip. None for no question."""
    text = " ".join(question.split())[:FOLLOW_UP_MAX_CHARS]
    if not text:
        return None
    value = json.dumps({"chat_id": chat_id, "message_id": message_id, "question": text})
    return _FOLLOW_UP_KEY.format(user_id=user_id), value


async def latest_follow_up(redis: Redis, user_id: UUID) -> FollowUp | None:
    """The question ``follow_up_entry`` kept, if it is still there."""
    try:
        raw = await redis.get(_FOLLOW_UP_KEY.format(user_id=user_id))
    except Exception:
        logger.warning("Follow-up question unreadable", exc_info=True)
        return None
    try:
        data = json.loads(raw) if isinstance(raw, str | bytes) else None
        if not isinstance(data, dict) or not isinstance(data.get("question"), str):
            return None
        return FollowUp(UUID(data["chat_id"]), UUID(data["message_id"]), data["question"])
    except (ValueError, KeyError, TypeError):
        return None
