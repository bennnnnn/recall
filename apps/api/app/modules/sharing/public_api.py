"""A shared link in a browser: its page, the page's files, and the app-link files.

``GET /s/{id}`` is the chat's copy as a web page (``page``), for anyone holding the link,
signed in or not; a deleted or unknown link is a 404 page. ``/s/assets/*`` are its script,
icon and preview picture. ``/.well-known/apple-app-site-association`` and
``/.well-known/assetlinks.json`` let the phone open ``/s/*`` in the app (``app_links``).
None of these is in the API schema: they are a website, not the API.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import get_db
from app.core.deps import get_settings_dep
from app.modules.sharing import app_links
from app.modules.sharing import service as sharing_service
from app.modules.sharing.api import PUBLIC_HEADERS
from app.modules.sharing.page import (
    ASSET_PATH,
    ICON_FILE,
    PAGE_CSP,
    PREVIEW_FILE,
    SCRIPT_FILE,
    PageLinks,
    SharedPage,
    gone_page_html,
    shared_page_html,
)

router = APIRouter(include_in_schema=False)

_ASSETS_DIR = Path(__file__).resolve().parent / "assets"
# Each served file and its type, keyed by its published name: a request's name only picks
# one of these paths, never builds one.
_ASSETS = {
    name: (_ASSETS_DIR / name, media_type)
    for name, media_type in (
        (SCRIPT_FILE, "text/javascript; charset=utf-8"),
        (ICON_FILE, "image/png"),
        (PREVIEW_FILE, "image/png"),
    )
}
_ASSET_CACHE = "public, max-age=86400"
_APP_LINK_CACHE = "public, max-age=3600"
_PAGE_HEADERS = {
    **PUBLIC_HEADERS,
    "Content-Security-Policy": PAGE_CSP,
    "Referrer-Policy": "no-referrer",
    # The Get Recall button follows the reader's device.
    "Vary": "User-Agent",
}


def _links(request: Request, settings: Settings, share_id: str) -> PageLinks:
    base = sharing_service.public_base_url(settings, str(request.base_url)).rstrip("/")
    return PageLinks(
        page_url=sharing_service.share_url(base, share_id),
        image_url=f"{base}{ASSET_PATH}/{PREVIEW_FILE}",
        get_app_url=app_links.get_app_url(settings, request.headers.get("user-agent", "")),
    )


@router.get(f"{ASSET_PATH}/{{name}}")
async def share_asset(name: str) -> Response:
    asset = _ASSETS.get(name)
    if asset is None:
        return Response(status_code=404)
    path, media_type = asset
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": _ASSET_CACHE})


@router.get(f"{sharing_service.SHARE_PATH}/{{share_id}}", response_class=HTMLResponse)
async def share_page(
    share_id: str,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> HTMLResponse:
    links = _links(request, settings, share_id)
    share = (
        await sharing_service.public_share(session, share_id)
        if settings.share_links_enabled
        else None
    )
    if share is None:
        # No link, so no sharer's language: the reader's own, as the browser names it.
        reader = request.headers.get("accept-language", "").split(",", 1)[0]
        return HTMLResponse(gone_page_html(reader, links), status_code=404, headers=_PAGE_HEADERS)
    page = SharedPage(
        title=share.title,
        locale=share.locale,
        created_at=share.created_at,
        messages=sharing_service.snapshot_of(share),
    )
    return HTMLResponse(shared_page_html(page, links), headers=_PAGE_HEADERS)


def _app_link_file(payload: object) -> Response:
    if payload is None:
        return Response(status_code=404)
    return JSONResponse(payload, headers={"Cache-Control": _APP_LINK_CACHE})


@router.get("/.well-known/apple-app-site-association")
async def apple_app_site_association(
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    return _app_link_file(app_links.apple_app_site_association(settings))


@router.get("/.well-known/assetlinks.json")
async def android_asset_links(settings: Settings = Depends(get_settings_dep)) -> Response:
    return _app_link_file(app_links.android_asset_links(settings))
