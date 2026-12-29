"""Removing a fact end to end: its older versions, and the chat snippets that repeat it.

Deleting "User lives in Lisbon" also deletes the "User lives in Nairobi" row it
superseded, and drops the past-chat snippets that would put either back into a
prompt through chat-history recall. The snippets are purged from the recall index
when the user removes the fact, and no turn said before then is indexed after it
(``history_rag.note_forget``); the messages stay in their chats. A fact the memory model drops on
its own keeps them (``purge=False``): the snippets near a routine fact are often whole
unrelated chats. Callers own the transaction.

The snippets go by what the fact was read from: the message it came from
(``source_message_id``), the reply to it, and the user's words that said it (``source_quote``),
wherever the user said them again. Similarity alone missed them: recall reads a snippet from
0.30 against the question, and the purge took only those 0.5 from the fact, so "I'm allergic to
peanuts, any snack ideas?" stayed and brought a deleted allergy back (pre-launch review H5). The
fact's names, in any line, and its vector still catch a restatement in other words, a reply's
"Noted, no peanuts" among them.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Memory
from app.modules.conversation import history_rag as chat_history_rag
from app.modules.memory.grounding import QUOTE_GAP

# A snippet this close to a removed fact says the same thing (retrieval itself
# reads snippets from 0.30 up, against the question rather than the fact).
_PURGE_MIN_SIMILARITY = 0.5
# Names in a fact ("Nairobi", "Uber"): capitalised words after its first word.
_NAME = re.compile(r"(?<![\w'])[A-Z][\w+#.-]*[\w+#]")
_NOT_NAMES = frozenset({"User", "User's", "I"})
# A line saved while the history is read may carry a time a little before that read began.
_READ_MARGIN = timedelta(minutes=1)


async def delete_fact_rows(
    session: AsyncSession,
    user_id: UUID,
    *memory_ids: UUID,
    purge: bool = True,
) -> set[UUID]:
    """Delete these facts and every older version they superseded. Returns the ids removed."""
    ids = set(memory_ids)
    frontier = set(memory_ids)
    while frontier:
        result = await session.execute(
            select(Memory.id).where(
                Memory.user_id == user_id, Memory.superseded_by_id.in_(frontier)
            )
        )
        frontier = {row[0] for row in result.all()} - ids
        ids |= frontier
    if purge:
        rows = await session.execute(
            select(Memory).where(Memory.user_id == user_id, Memory.id.in_(ids))
        )
        await purge_fact_chunks(session, user_id, rows.scalars().all())
    await session.execute(delete(Memory).where(Memory.user_id == user_id, Memory.id.in_(ids)))
    return ids


_REPLY_NAMES_MIN = 2


async def purge_fact_chunks(session: AsyncSession, user_id: UUID, facts: Iterable[Memory]) -> None:
    """Drop past-chat snippets that state these facts, so recall cannot bring them back. The
    caller records when (``history_rag.note_forget``)."""
    facts = list(facts)
    if not facts:
        return
    # The user's words said again in another chat are a source as much as the first.
    quotes = [QUOTE_GAP.split(quote) for fact in facts if (quote := fact.source_quote)]
    before = datetime.now(UTC) - _READ_MARGIN
    named = await chat_history_rag.lines_naming(session, user_id, quotes)
    # A turn being sent waits on this: the whole history is read before it, and under it only
    # what was said, and may have been indexed, meanwhile.
    await chat_history_rag.hold_index_writes(session, user_id)
    named += await chat_history_rag.lines_naming(session, user_id, quotes, since=before)
    first = [fact.source_message_id for fact in facts if fact.source_message_id is not None]
    sources = list(dict.fromkeys([*first, *named]))
    await chat_history_rag.forget_message_snippets(session, user_id, sources)
    # The reply to that line speaks to it ("With asthma, start slowly"), too long to sit near
    # the fact and with no name to find it by.
    await chat_history_rag.forget_reply_snippets(session, user_id, sources)
    # One statement for all the facts, not one each: a full page of them held every turn being
    # sent for up to three deletes a fact.
    vectors = select(Memory.embedding).where(Memory.id.in_([fact.id for fact in facts]))
    await chat_history_rag.forget_snippets_near(
        session, user_id, vectors, max_distance=1.0 - _PURGE_MIN_SIMILARITY
    )
    named_by = [names for fact in facts if (names := fact_names(fact.text or ""))]
    # Any line that names all of a fact: the user's own, and the assistant's restating it.
    # "Here's everything I have on you: … Job: Sip & Grind in Pilsen" is too long to sit near
    # the fact, and brought a deleted job back as "I can also see from your earlier chats"
    # (live chat round 2, 2026-12-06, jordan#152).
    await chat_history_rag.forget_snippets_naming(session, user_id, named_by, role="user")
    # A reply only by two names or more, each a whole word: one short name ("React") would
    # take every reply that says "reaction" (review of #2876).
    enough = [names for names in named_by if len(names) >= _REPLY_NAMES_MIN]
    await chat_history_rag.forget_snippets_naming(
        session, user_id, enough, role="assistant", whole_words=True
    )


def fact_names(text: str) -> list[str]:
    """Capitalised names in a fact, skipping its first word and "User"."""
    words = text.strip().split(maxsplit=1)
    rest = words[1] if len(words) > 1 else ""
    names: list[str] = []
    for match in _NAME.finditer(rest):
        name = match.group(0)
        if name not in _NOT_NAMES and name not in names:
            names.append(name)
    return names
