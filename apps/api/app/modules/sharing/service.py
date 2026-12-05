"""Shared links: make one from a chat, list and delete the user's, read one by its id.

A link is a copy of the chat when it was shared (``snapshot``): what its reader sees is
fixed then, and later messages are not in it. Its id is the only key: unguessable
(``secrets.token_urlsafe``), never the chat's. Deleting the chat or the account deletes
its links (FK CASCADE, and ``delete_user_rows`` in the account's delete).
"""

from __future__ import annotations

import re
import secrets
from http import HTTPStatus
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.exceptions import DomainError
from app.models.orm import User
from app.modules.conversation import history as chat_history
from app.modules.sharing import repository as shares_repo
from app.modules.sharing.models import ChatShare
from app.modules.sharing.page_copy import page_locale
from app.modules.sharing.repository import ShareRow
from app.modules.sharing.schemas import SharedMessageOut
from app.modules.sharing.snapshot import shared_messages

# A link keeps the chat's newest messages up to this many (a whole chat, all but rarely).
SHARE_MAX_MESSAGES = 1_000
# Links one account may hold: Settings lists every one.
SHARE_MAX_PER_USER = 200
# Links one account may make an hour, the flood bound (``sharing.api``).
SHARE_CREATES_PER_HOUR = 30
SHARE_RATE_LIMIT_CODE = "share_rate_limited"
SHARE_PATH = "/s"

_ID_BYTES = 16
_SHARE_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")
_LIMIT_CODE = "share_limit"


class ShareNotFoundError(DomainError):
    status_code = HTTPStatus.NOT_FOUND


def is_share_id(value: str) -> bool:
    """Whether ``value`` can be a link's id; anything else names no link and reads nothing."""
    return _SHARE_ID.fullmatch(value) is not None


def share_url(base_url: str, share_id: str) -> str:
    """The link: ``{base}/s/{id}``."""
    return f"{base_url.rstrip('/')}{SHARE_PATH}/{share_id}"


def public_base_url(settings: Settings, request_base: str) -> str:
    """Where links point: the configured share host, else the API as the request reached it."""
    return settings.public_share_base_url.strip() or request_base


async def create_share(session: AsyncSession, user: User, chat_id: UUID) -> ChatShare:
    """A link to the user's chat as it is now. Not theirs or gone: 404, as for any chat."""
    chat = await chat_history.get_chat(session, chat_id, user.id)
    if chat is None:
        raise ShareNotFoundError("Chat not found")
    if await shares_repo.count_for_user(session, user.id) >= SHARE_MAX_PER_USER:
        raise DomainError(
            "You have too many shared links. Delete some in Settings → Data controls.",
            status_code=HTTPStatus.CONFLICT,
            code=_LIMIT_CODE,
        )
    rows = await chat_history.recent_messages(session, chat.id, limit=SHARE_MAX_MESSAGES)
    share = ChatShare(
        id=secrets.token_urlsafe(_ID_BYTES),
        user_id=user.id,
        chat_id=chat.id,
        title=chat.title,
        locale=page_locale(user.locale),
        messages=shared_messages((row.role, row.content) for row in rows),
    )
    return await shares_repo.add(session, share)


async def list_shares(session: AsyncSession, user_id: UUID) -> list[ShareRow]:
    """Every link of the user, newest first (Settings)."""
    return await shares_repo.list_for_user(session, user_id, limit=SHARE_MAX_PER_USER)


async def export_shares(session: AsyncSession, user_id: UUID) -> list[ChatShare]:
    """Every link of the user with its copy of the chat, newest first (the data export):
    the copy keeps a reply regenerated or a message deleted since, so it is exported too."""
    return await shares_repo.list_copies_for_user(session, user_id, limit=SHARE_MAX_PER_USER)


async def delete_share(session: AsyncSession, user_id: UUID, share_id: str) -> None:
    """Deletes the user's link. Another account's, or one gone: 404, as an unknown id."""
    if not is_share_id(share_id) or not await shares_repo.delete_one(session, user_id, share_id):
        raise ShareNotFoundError("Shared link not found")


async def delete_all_shares(session: AsyncSession, user_id: UUID) -> None:
    await shares_repo.delete_all_for_user(session, user_id)


def snapshot_of(share: ChatShare) -> list[SharedMessageOut]:
    """The link's messages, read back through their schema."""
    return [SharedMessageOut.model_validate(message) for message in share.messages]


async def public_share(session: AsyncSession, share_id: str) -> ChatShare | None:
    """The link's copy, for anyone holding it; None for an id that names none."""
    if not is_share_id(share_id):
        return None
    return await shares_repo.get(session, share_id)


async def delete_user_rows(session: AsyncSession, user_id: UUID) -> None:
    """Every link of a deleted account; no commit (``account.lifecycle``)."""
    await shares_repo.delete_all_for_user(session, user_id, commit=False)
