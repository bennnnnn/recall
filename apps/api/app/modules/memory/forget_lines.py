"""A forget drops the user's own past-chat lines that say what it names, saved fact or not.

"forget that my laptop wifi keeps dropping" found no saved fact, and the next "what do you
know about me" read the wifi back from the earlier chat's line (live chat, 2026-12-03,
daniel#130-#132). A fact the forget removes takes its own lines with it (``erase``); this
is for what only a chat held.

A deleted line never comes back, so a line goes only when it says the thing: what the
forget names as a phrase of the user's own words (``named_phrases``), never the whole line,
at erase's similarity bar, and with every content word of the phrase in the line
(``forget_match.phrase_names_fact``). Measured with the embedding model on the reviewer's
cases and the live chat's 590 user lines (``tests/modules/memory/test_forget_lines.py``):
whole lines and a 0.4 bar took "I got promoted to shift lead" for "forget the wifi thing",
"my laptop battery dies fast" for "my laptop wifi keeps dropping", and "hotel wifi" for
"my wifi password". A line missed stays recallable; a line taken wrongly is lost.
"""

from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from app.core.config import Settings
from app.core.db import SessionLocal
from app.modules.memory.commands import forget_requests
from app.modules.memory.forget_match import names_nothing, phrase_names_fact

logger = logging.getLogger(__name__)

# erase's bar for a snippet that says a removed fact (``erase._PURGE_MIN_SIMILARITY``).
MIN_SIMILARITY = 0.5
# The forget waits this long at most for each phrase's embedding, before the reply.
_EMBED_SECONDS = 2.0
_PHRASE_CHARS = 120


def named_phrases(line: str, model_words: str = "") -> list[str]:
    """What a forget line names, in the user's own words: the memory model's phrase when it
    is words of the line, and the words after "forget that/my/about …" (``forget_requests``).
    A phrase that names nothing of its own ("that stuff", "it") is none."""
    found: list[str] = []
    said = " ".join(line.casefold().split())
    words = " ".join(model_words.split())
    if words and words.casefold() in said:
        found.append(words)
    found.extend(forget_requests(line))
    named: list[str] = []
    for phrase in found:
        phrase = phrase.strip(" .,!?")[:_PHRASE_CHARS]
        if (
            phrase
            and not names_nothing(phrase)
            and phrase.casefold() not in map(str.casefold, named)
        ):
            named.append(phrase)
    return named


async def forget_said_lines(settings: Settings, user_id: UUID, phrases: list[str]) -> int:
    """Drop the user's own past-chat lines that say one of ``phrases``; how many went. The
    messages stay in their chats. Best effort: a failure drops nothing more and never
    reaches the reply."""
    if not settings.chat_history_rag_enabled or not phrases:
        return 0
    from app.gateways import embedding_gateway
    from app.modules.conversation import history_rag

    removed = 0
    for phrase in phrases:
        try:
            async with asyncio.timeout(_EMBED_SECONDS):
                vector = await embedding_gateway.embed_text(settings, phrase)
            if not vector:
                continue
            async with SessionLocal() as session:
                near = await history_rag.user_lines_near(
                    session, user_id, vector, min_similarity=MIN_SIMILARITY
                )
                ids = [chunk for chunk, text in near if phrase_names_fact(phrase, text)]
                await history_rag.forget_snippets(session, user_id, ids)
                await session.commit()
            removed += len(ids)
        except Exception:
            logger.warning(
                "Forget's past-chat lines not dropped user_id=%s", user_id, exc_info=True
            )
    logger.info("forget_lines user_id=%s phrases=%s removed=%s", user_id, len(phrases), removed)
    return removed
