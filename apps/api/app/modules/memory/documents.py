"""Memory as documents for the Memory screen: You and Topics, the fixed list
(``topics``). A fact an old area page held reads under Other (``notes``)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Memory
from app.modules.memory import repository as memories_repo
from app.modules.memory.topics import STANDARD_BY_KEY, TopicGroup, fact_topic

_GROUP_ORDER: dict[TopicGroup, int] = {"you": 0, "topics": 1}
_EARLIEST = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True)
class MemoryDocument:
    key: str
    group: TopicGroup
    # English (the app shows its own translation by key).
    title: str
    summary: str
    updated_at: datetime | None
    facts: list[Memory]


def _fact_time(fact: Memory) -> datetime | None:
    return fact.updated_at or fact.created_at


def build_documents(facts: list[Memory]) -> list[MemoryDocument]:
    """One document per topic that has facts, in reading order within each group."""
    by_topic: dict[str, list[Memory]] = {}
    for fact in facts:
        by_topic.setdefault(fact_topic(fact), []).append(fact)

    documents: list[MemoryDocument] = []
    for key, members in by_topic.items():
        # Oldest first, so a document reads in the order it was learned.
        members.sort(key=lambda fact: fact.created_at or _EARLIEST)
        times = [time for time in (_fact_time(fact) for fact in members) if time is not None]
        spec = STANDARD_BY_KEY[key]
        documents.append(
            MemoryDocument(
                key=key,
                group=spec.group,
                title=spec.title,
                summary=spec.summary,
                updated_at=max(times) if times else None,
                facts=members,
            )
        )
    documents.sort(key=lambda doc: (_GROUP_ORDER[doc.group], doc.title.casefold()))
    return documents


async def list_documents(session: AsyncSession, user_id: UUID) -> list[MemoryDocument]:
    """The pages of the facts Recall uses. A muted fact is the server's own state (recheck,
    the sensitive switch, a chat "mute") and is on no page; a page with none in use is not
    listed."""
    facts = await memories_repo.list_for_user(session, user_id, include_muted=False)
    return build_documents(facts)
