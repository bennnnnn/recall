"""A shared link someone reported: find it by its id or URL, and delete it.

The delete is sharing's own (``sharing.service.delete_share``), as the owner's account
makes it: the page and the copy go together, exactly as when the sharer deletes the link.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sharing import service as sharing_service

# The link's title, never its copy of the chat.
LINK_BY_ID = text(
    """
    SELECT chat_shares.id, chat_shares.title, chat_shares.created_at, chat_shares.user_id,
           users.email
    FROM chat_shares
    JOIN users ON users.id = chat_shares.user_id
    WHERE chat_shares.id = :share_id
    """
)


@dataclass(frozen=True)
class Link:
    share_id: str
    title: str | None
    created_at: datetime
    user_id: UUID
    email: str


def _around(char: str) -> bool:
    """What a link is pasted inside or ends a sentence with: any space (a non-breaking one
    included), punctuation (brackets, an email's curly quotes, a full stop) or symbol
    (``<>``), but the ``-`` and ``_`` of a link id's alphabet (``sharing.is_share_id``)."""
    return char.isspace() or (unicodedata.category(char)[0] in "PS" and char not in "-_")


def _trimmed(text: str) -> str:
    start, end = 0, len(text)
    while start < end and _around(text[start]):
        start += 1
    while end > start and _around(text[end - 1]):
        end -= 1
    return text[start:end]


def share_id_of(reported: str) -> str | None:
    """The id in what was reported: the link's URL (``…/s/<id>``, any host, a query or a
    trailing slash after it) or the bare id, with the brackets, quotes, spaces or full stop it
    was pasted in. None when it names no link."""
    path = _trimmed(reported).split("?", 1)[0].split("#", 1)[0].rstrip("/")
    candidate = path.rsplit("/", 1)[-1]
    return candidate if sharing_service.is_share_id(candidate) else None


async def find_link(session: AsyncSession, share_id: str) -> Link | None:
    row = (await session.execute(LINK_BY_ID, {"share_id": share_id})).first()
    if row is None:
        return None
    return Link(row.id, row.title, row.created_at, row.user_id, row.email)


async def delete_link(session: AsyncSession, share_id: str) -> bool:
    """Deletes the link as its sharer's delete does; False when it is already gone."""
    link = await find_link(session, share_id)
    if link is None:
        return False
    try:
        await sharing_service.delete_share(session, link.user_id, share_id)
    except sharing_service.ShareNotFoundError:
        # Its sharer deleted it between the read and the delete.
        return False
    return True
