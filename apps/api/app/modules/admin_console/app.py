"""The admin's web app: three pages and the one write, for a browser on this Mac only."""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Form, Query
from fastapi.responses import HTMLResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.modules.admin_console import dead_letters, links, pages, queries
from app.modules.admin_console.config import LOCAL_HOST_NAMES
from app.modules.admin_console.database import SessionOpener, Sources
from app.modules.sharing import service as sharing_service
from app.services.quota import utc_today

# Nothing it shows is for a cache, a frame or another site.
_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
    "form-action 'self'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def _html(body: str, status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(body, status_code=status_code, headers=_HEADERS)


def build_app(sources: Sources) -> FastAPI:
    """The admin over ``sources``. Its delete form carries a token made at start, so a page
    elsewhere that posts to it is refused (the browser sends no token it never saw)."""
    csrf = secrets.token_urlsafe(32)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        await sources.close()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(LOCAL_HOST_NAMES))

    @app.get("/")
    async def overview() -> HTMLResponse:
        today = utc_today()
        async with sources.read() as session:
            days = await queries.days(session, today)
            today_spenders = await queries.top_spenders(session, today, today)
            window = await queries.top_spenders(session, queries.window_start(today), today)
            plans = await queries.plan_counts(session)
            pros = await queries.pro_accounts(session)
        failed = await dead_letters.shown(sources.redis)
        return _html(pages.overview_page(days, today_spenders, window, plans, pros, failed))

    @app.get("/account")
    async def account(q: str = "") -> HTMLResponse:
        if not q.strip():
            return _html(pages.account_page(q, None, None, []))
        async with sources.read() as session:
            found = await queries.find_account(session, q)
            if found is None:
                return _html(pages.account_page(q, None, None, []))
            usage = await queries.account_usage(session, found.user_id, utc_today())
            shared = await sharing_service.list_shares(session, found.user_id)
        return _html(pages.account_page(q, found, usage, shared))

    @app.get("/link")
    async def link(reported: str = Query("", alias="id")) -> HTMLResponse:
        share_id = links.share_id_of(reported)
        found = None
        if share_id is not None:
            async with sources.read() as session:
                found = await links.find_link(session, share_id)
        token = csrf if sources.write is not None else None
        return _html(pages.link_page(reported, share_id, found, csrf=token))

    if sources.write is not None:
        _add_delete(app, sources.write, csrf)
    return app


def _add_delete(app: FastAPI, write: SessionOpener, csrf: str) -> None:
    """The one write. Without a write URL it is not there at all: the route answers 404."""

    @app.post("/link/delete")
    async def delete(
        share_id: str = Form(""),
        csrf_token: str = Form("", alias="csrf"),
        confirm: str = Form(""),
    ) -> HTMLResponse:
        if not secrets.compare_digest(csrf_token.encode(), csrf.encode()):
            return _html(pages.refused_page("Open the link's page here and delete from it."), 403)
        if confirm != "yes":
            return _html(pages.refused_page("Tick the box to confirm the delete."), 400)
        if not sharing_service.is_share_id(share_id):
            return _html(pages.refused_page("That is not a shared link's id."), 400)
        async with write() as session:
            deleted = await links.delete_link(session, share_id)
        return _html(pages.deleted_page(share_id, deleted))
