"""A shared link someone reported: find it by its id or URL, and delete it.

The delete is sharing's own (``sharing.service.delete_share``), as the owner's account
makes it: the page and the copy go together, exactly as when the sharer deletes the link.
"""

from __future__ import annotations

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


# What a link is pasted inside or ends a sentence with ("<https://…/s/id>", "(…/s/id).");
# none of these is in a link id's alphabet (``sharing.service.is_share_id``).
_AROUND = "<>()[]{}\"'`.,;:!? \t\r\n"


def share_id_of(reported: str) -> str | None:
    """The id in what was reported: the link's URL (``…/s/<id>``, any host, a query or a
    trailing slash after it) or the bare id, with the brackets, quotes or full stop it was
    pasted in. None when it names no link."""
    path = reported.strip(_AROUND).split("?", 1)[0].split("#", 1)[0].rstrip("/")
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
