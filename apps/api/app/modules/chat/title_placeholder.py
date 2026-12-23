"""A chat titled before it had anything to name, waiting for a turn that does.

Small talk the server reads by its structure ("hi", "thanks") queues no title at all: the
chat's first exchange with a subject names it (``title_turns.first_title_due``). A message the
title model says names nothing yet, in any language ("Ayúdame con mi tarea", "Hola\n¿cómo
estás?"), is titled from that turn anyway: "Greeting", or "Photo" or "File" for a vague
caption beside one. The user's real question came next, and the title never changed, so
the drawer and memory's "From" links said "Greeting" (2026-11-28). The ``topic`` job now
leaves a note here for such a title (``titles.ChatTitle.nothing_to_name``,
``titles.may_be_placeholder``). While the note stands, each later turn's post-turn jobs
ask for the title again (``post_turn``; only a chat still titled as the note says reads
it), at most ``RETITLE_TRIES`` times; the first turn with a subject replaces the
placeholder, and the note goes. A user's rename drops it too, and the replacement
itself only lands on the title the job set (``conversation.replace_title``), so a chat the
user named is never titled again.

The note is the job's record, not the title's words: a chat the user named "Greeting"
carries none. Best-effort throughout: a Redis error is logged and reads as no note.
"""

import logging
from uuid import UUID

from redis.asyncio import Redis

from app.core.log_text import log_safe

logger = logging.getLogger(__name__)

_KEY = "chat_title_placeholder:{chat_id}"
# A chat picked up again after a month keeps its placeholder.
_KEPT_SECONDS = 30 * 24 * 3600
# Later turns that may each ask once: a chat of small talk stops paying for titles.
RETITLE_TRIES = 3


def _key(chat_id: UUID) -> str:
    return _KEY.format(chat_id=chat_id)


def retitle_job_key(chat_id: UUID, turn_key: str) -> str:
    """One ask per turn: a redelivered job does not ask twice."""
    return f"topic:{chat_id}:retitle:{turn_key}"


async def remember_placeholder(redis: Redis, chat_id: UUID, title: str) -> None:
    """The job titled ``chat_id`` ``title`` from a turn with nothing to name."""
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.delete(_key(chat_id))
            pipe.hset(_key(chat_id), mapping={"title": title, "tries": 0})
            pipe.expire(_key(chat_id), _KEPT_SECONDS)
            await pipe.execute()
    except Exception:
        logger.warning("Title placeholder note failed chat_id=%s", chat_id, exc_info=True)


async def placeholder_title(redis: Redis, chat_id: UUID) -> str | None:
    """The placeholder title a later turn may replace, or None (named, renamed, or tried)."""
    try:
        note = await redis.hgetall(_key(chat_id))
    except Exception:
        logger.warning("Title placeholder read failed chat_id=%s", log_safe(chat_id), exc_info=True)
        return None
    if not isinstance(note, dict):
        return None
    title, tries = note.get("title"), note.get("tries")
    if not isinstance(title, str) or not title.strip():
        return None
    try:
        tried = int(tries or 0)
    except (TypeError, ValueError):
        return None
    return title if tried < RETITLE_TRIES else None


async def count_try(redis: Redis, chat_id: UUID) -> None:
    """A later turn that still named nothing; past ``RETITLE_TRIES`` the note goes."""
    key = _key(chat_id)
    try:
        # Never a note without its title or its expiry: one already gone stays gone, and one
        # forgotten between the two calls (another job named the chat) is dropped again.
        if not await redis.exists(key):
            return
        tries = await redis.hincrby(key, "tries", 1)
        if tries >= RETITLE_TRIES or not await redis.hexists(key, "title"):
            await redis.delete(key)
    except Exception:
        logger.warning("Title placeholder count failed chat_id=%s", chat_id, exc_info=True)


async def was_asked(redis: Redis, chat_id: UUID, turn_key: str) -> bool:
    """Whether this turn's exchange was asked for a title already (``claim_ask``)."""
    try:
        return bool(await redis.hexists(_key(chat_id), f"asked:{turn_key}"))
    except Exception:
        logger.warning("Title placeholder read failed chat_id=%s", log_safe(chat_id), exc_info=True)
        return True


async def claim_ask(redis: Redis, chat_id: UUID, turn_key: str) -> bool:
    """The first ask for this turn's exchange while the note stands; a second (the catch-up
    after the turn's own, or a redelivery) is refused, so one answer is paid for once."""
    key = _key(chat_id)
    try:
        if not await redis.exists(key):
            return False
        claimed = bool(await redis.hsetnx(key, f"asked:{turn_key}", 1))
        if not await redis.hexists(key, "title"):
            await redis.delete(key)
            return False
        return claimed
    except Exception:
        logger.warning(
            "Title placeholder claim failed chat_id=%s", log_safe(chat_id), exc_info=True
        )
        return False


async def forget_placeholder(redis: Redis, chat_id: UUID) -> None:
    """The chat has a real name now (the job's, or the user's own)."""
    try:
        await redis.delete(_key(chat_id))
    except Exception:
        logger.warning(
            "Title placeholder delete failed chat_id=%s", log_safe(chat_id), exc_info=True
        )


async def release_ask(redis: Redis, chat_id: UUID, turn_key: str) -> None:
    """A failed or cancelled attempt has no answer. Let a redelivery try again."""
    try:
        await redis.hdel(_key(chat_id), f"asked:{turn_key}")
    except Exception:
        logger.warning("Title claim release failed chat_id=%s", log_safe(chat_id), exc_info=True)
