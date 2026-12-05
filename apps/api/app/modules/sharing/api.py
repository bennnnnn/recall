"""Shared links over HTTP: the owner's routes under ``/chats`` and a link's public copy.

``POST /chats/{id}/share`` makes a link, ``GET /chats/shares`` lists the user's and
``DELETE /chats/shares[/{id}]`` deletes one or all of them. ``GET /shares/{id}`` is the
copy for anyone holding the link (the phone's read-only view); its page is
``public_api``. With ``share_links_enabled`` off every route answers 404.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import get_db
from app.core.delete_confirmation import DeleteConfirmation, require_delete_confirmation
from app.core.deps import get_current_user, get_redis, get_settings_dep
from app.core.rate_limit import allow_request_unless_down
from app.exceptions import RateLimitedError
from app.models.orm import User
from app.modules.sharing import service as sharing_service
from app.modules.sharing.repository import ShareRow
from app.modules.sharing.schemas import (
    PublicShareOut,
    ShareListOut,
    ShareOut,
)

_HOUR_SECONDS = 3600
# A link's copy is not for search engines or a shared cache.
PUBLIC_HEADERS = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"}


async def require_share_links(settings: Settings = Depends(get_settings_dep)) -> None:
    """The kill switch: off, every sharing route answers as for an unknown link."""
    if not settings.share_links_enabled:
        raise sharing_service.ShareNotFoundError("Not found")


router = APIRouter(tags=["sharing"], dependencies=[Depends(require_share_links)])


def _share_out(row: ShareRow, base_url: str) -> ShareOut:
    return ShareOut(
        id=row.id,
        url=sharing_service.share_url(base_url, row.id),
        chat_id=row.chat_id,
        title=row.title,
        created_at=row.created_at,
    )


@router.post("/chats/{chat_id}/share", response_model=ShareOut, status_code=status.HTTP_201_CREATED)
async def create_share(
    chat_id: UUID,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings_dep),
) -> ShareOut:
    allowed = await allow_request_unless_down(
        redis,
        f"rate:share:{user.id}",
        limit=sharing_service.SHARE_CREATES_PER_HOUR,
        window_seconds=_HOUR_SECONDS,
    )
    if not allowed:
        # Its own code: an hour's wait, unlike the request limiter's minute (``rate_limited``).
        raise RateLimitedError(
            "Too many shared links. Try again later.",
            retry_after_seconds=_HOUR_SECONDS,
            code=sharing_service.SHARE_RATE_LIMIT_CODE,
        )
    share = await sharing_service.create_share(session, user, chat_id)
    row = ShareRow(share.id, share.chat_id, share.title, share.created_at)
    return _share_out(row, sharing_service.public_base_url(settings, str(request.base_url)))


@router.get("/chats/shares", response_model=ShareListOut)
async def list_shares(
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> ShareListOut:
    base_url = sharing_service.public_base_url(settings, str(request.base_url))
    rows = await sharing_service.list_shares(session, user.id)
    return ShareListOut(shares=[_share_out(row, base_url) for row in rows])


@router.delete("/chats/shares", status_code=status.HTTP_204_NO_CONTENT)
async def delete_all_shares(
    body: DeleteConfirmation | None = None,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> None:
    require_delete_confirmation(body, "Confirm the deletion to delete every shared link.")
    await sharing_service.delete_all_shares(session, user.id)


@router.delete("/chats/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_share(
    share_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> None:
    await sharing_service.delete_share(session, user.id, share_id)


@router.get("/shares/{share_id}", response_model=PublicShareOut)
async def read_share(
    share_id: str,
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> PublicShareOut:
    """A link's copy of the chat. No sign-in: holding the link is the permission."""
    share = await sharing_service.public_share(session, share_id)
    if share is None:
        raise sharing_service.ShareNotFoundError("Shared link not found")
    response.headers.update(PUBLIC_HEADERS)
    return PublicShareOut(
        id=share.id,
        title=share.title,
        locale=share.locale,
        created_at=share.created_at,
        messages=sharing_service.snapshot_of(share),
    )
