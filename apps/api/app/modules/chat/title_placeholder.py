"""A chat titled before it had anything to name, waiting for a turn that does.

A chat that opens with "hi" is titled from that turn, which names nothing: "Greeting". The
user's real question came next, and the title never changed, so the drawer and memory's
"From" links said "Greeting" (2026-11-28). The ``topic`` job now says when the turn it
titled from had nothing to name (``titles.ChatTitle.nothing_to_name``) and leaves a note
here. While the note stands, each later turn's post-turn jobs ask for the title again
(``post_turn``; only a chat still titled as the job titles small talk reads the note), at
most ``RETITLE_TRIES`` times; the first turn with a subject replaces
the placeholder, and the note goes. A user's rename drops it too, and the replacement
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
        # Never a note without its title or its expiry: one already gone stays gone.
        if not await redis.exists(key):
            return
        if await redis.hincrby(key, "tries", 1) >= RETITLE_TRIES:
            await redis.delete(key)
    except Exception:
        logger.warning("Title placeholder count failed chat_id=%s", chat_id, exc_info=True)


async def forget_placeholder(redis: Redis, chat_id: UUID) -> None:
    """The chat has a real name now (the job's, or the user's own)."""
    try:
        await redis.delete(_key(chat_id))
    except Exception:
        logger.warning(
            "Title placeholder delete failed chat_id=%s", log_safe(chat_id), exc_info=True
        )
