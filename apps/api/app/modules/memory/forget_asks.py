"""What the user asked memory to forget or stop mentioning, in their own words, so it holds.

A forget deletes the fact and cuts off the lines before it, but later lines said it again in
passing and the pass learned it back: Sofia's "deja de mencionar mi trabajo" was undone by
"mañana entro a las 8 de la noche otra vez", and Jordan's forgotten cover-letter preference
came back (live chat round 2, 2026-12-06). Each pass now reads the user's forget lines and
learns nothing they name unless a new line tells it again as news (``llm.FORGOTTEN_RULE``).

Kept in Redis beside the forget's cut-off (``history_rag.note_forget``): the newest
``_KEEP`` lines, each cut to ``_WORDS_MAX`` characters, for ``_TTL_SECONDS``. Only the user's
line is kept, never the fact it removed. "Forget everything" clears them with the facts, and
a line's hold ends when the user tells its subject again as news (``pass_reads``).
Best effort: Redis down keeps nothing and reads none, as before.
"""

from __future__ import annotations

import logging
from uuid import UUID

from app.modules.memory.text import classify_memory_sensitivity, is_sensitive_memory_text

logger = logging.getLogger(__name__)

_KEY = "recall:memory:forget_asks:{}"
_KEEP = 20
_WORDS_MAX = 300
_TTL_SECONDS = 400 * 24 * 3600


async def note_forget_ask(user_id: UUID, line: str) -> None:
    """Keep the user's forget line (newest first in Redis, oldest dropped past ``_KEEP``)."""
    words = " ".join(line.split())[:_WORDS_MAX]
    if not words:
        return
    from app.core.redis import get_redis_client

    key = _KEY.format(user_id)
    try:
        redis = get_redis_client()
        await redis.lrem(key, 0, words)
        await redis.lpush(key, words)
        await redis.ltrim(key, 0, _KEEP - 1)
        await redis.expire(key, _TTL_SECONDS)
    except Exception:
        logger.info("forget ask not recorded user_id=%s", user_id, exc_info=True)


async def forget_asks(user_id: UUID) -> tuple[str, ...]:
    """The user's kept forget lines, oldest first; none when Redis has none or is down."""
    from app.core.redis import get_redis_client

    try:
        raw = await get_redis_client().lrange(_KEY.format(user_id), 0, _KEEP - 1)
    except Exception:
        logger.info("forget asks not read user_id=%s", user_id, exc_info=True)
        return ()
    said = [item.decode() if isinstance(item, bytes) else str(item) for item in raw or []]
    return tuple(reversed(said))


async def retire_forget_ask(user_id: UUID, line: str) -> None:
    """Stop holding one forget line: the user told its subject again as news."""
    from app.core.redis import get_redis_client

    try:
        await get_redis_client().lrem(_KEY.format(user_id), 0, line)
    except Exception:
        logger.info("forget ask not retired user_id=%s", user_id, exc_info=True)


async def clear_forget_asks(user_id: UUID) -> None:
    """Drop every kept forget line: memory was cleared, so nothing is left to hold."""
    from app.core.redis import get_redis_client

    try:
        await get_redis_client().delete(_KEY.format(user_id))
    except Exception:
        logger.info("forget asks not cleared user_id=%s", user_id, exc_info=True)


# Jordan's "stop mentioning my job" deleted the fact, and "what do you know about me now" was
# answered "I can also see from your earlier chats: you work at Sip & Grind" (live chat round
# 2, 2026-12-06, jordan#152): past-chat snippets said before the forget still hold it.
HELD_BACK = (
    "The user asked you to forget or stop mentioning these, in their own words. Leave "
    "anything about them out of your reply, even when a snippet above holds it:"
)


def _private(line: str) -> bool:
    """Whether the line names a private matter, by the store's own checks."""
    return classify_memory_sensitivity(line) != "normal" or is_sensitive_memory_text(line)


async def holding_back(user_id: UUID, block: str) -> str:
    """A past-chat block with the user's forget lines after it, so the reply leaves out what
    a snippet said before the forget; the block as it is with none (or none to read)."""
    if not block:
        return block
    # A line about a private matter ("forget that I have herpes") is not shown to a reply
    # about anything else: its snippets were purged with the fact (review of #2876).
    asks = [line for line in await forget_asks(user_id) if not _private(line)]
    if not asks:
        return block
    said = "\n".join(f"- {line}" for line in asks)
    return f"{block}\n\n{HELD_BACK}\n{said}"
