"""The admin's own connections: never the app's engine, which ``DATABASE_URL`` names."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from app.core.database_url import pool_recycle_seconds_for_url, prepare_asyncpg_url
from app.modules.admin_console.config import AdminConsoleSettings

SessionOpener = Callable[[], AbstractAsyncContextManager[AsyncSession]]

# Neon's console gives ``postgresql://``; SQLAlchemy needs the driver named.
_DRIVERLESS = ("postgresql://", "postgres://")
_ASYNCPG = "postgresql+asyncpg://"
# One person reads it: a page needs a connection or two, and a slow one fails, not hangs.
_POOL_SIZE = 2
_CONNECT_TIMEOUT_S = 10
_STATEMENT_TIMEOUT_S = 30
_REDIS_TIMEOUT_S = 5


def asyncpg_url(url: str) -> str:
    """``url`` with the asyncpg driver named, as Neon's console URL does not."""
    for prefix in _DRIVERLESS:
        if url.startswith(prefix):
            return _ASYNCPG + url[len(prefix) :]
    return url


def make_engine(url: str) -> AsyncEngine:
    clean, connect_args = prepare_asyncpg_url(asyncpg_url(url))
    return create_async_engine(
        clean,
        connect_args={
            **connect_args,
            "timeout": _CONNECT_TIMEOUT_S,
            "command_timeout": _STATEMENT_TIMEOUT_S,
        },
        pool_size=_POOL_SIZE,
        max_overflow=0,
        pool_recycle=pool_recycle_seconds_for_url(clean),
        # A page opened after the database slept (Neon suspends an idle compute) must not
        # fail on a dead pooled connection; two connections make the ping's trip cheap.
        pool_pre_ping=True,
        # A failed statement's error would otherwise quote its parameters: an email.
        hide_parameters=True,
    )


def read_session_of(engine: AsyncEngine) -> SessionOpener:
    """Sessions whose transaction is read-only before its first query, and rolled back:
    nothing the admin reads with can write, even with a URL that could."""

    @asynccontextmanager
    async def opened() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            await session.execute(text("SET TRANSACTION READ ONLY"))
            try:
                yield session
            finally:
                await session.rollback()

    return opened


def write_session_of(engine: AsyncEngine) -> SessionOpener:
    """Sessions for the one write: the code it calls commits (``links.delete_link``)."""

    @asynccontextmanager
    async def opened() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session

    return opened


@dataclass(frozen=True)
class Sources:
    """What the pages read and write through; tests hand in their own."""

    read: SessionOpener
    # None: no write URL, so no delete is offered or taken.
    write: SessionOpener | None
    # None: no Redis URL, so the failed jobs are not read.
    redis: Redis | None
    close: Callable[[], Awaitable[None]]


def open_sources(settings: AdminConsoleSettings) -> Sources:
    """The engines and client the settings name. A read URL is required."""
    if not settings.database_url:
        raise ValueError('Set ADMIN_DATABASE_URL (docs/PRODUCTION.md, "Local admin").')
    read_engine = make_engine(settings.database_url)
    write_engine = make_engine(settings.write_database_url) if settings.write_database_url else None
    redis = (
        Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=_REDIS_TIMEOUT_S,
            socket_timeout=_REDIS_TIMEOUT_S,
        )
        if settings.redis_url
        else None
    )

    async def close() -> None:
        await read_engine.dispose()
        if write_engine is not None:
            await write_engine.dispose()
        if redis is not None:
            await redis.aclose()

    return Sources(
        read=read_session_of(read_engine),
        write=write_session_of(write_engine) if write_engine is not None else None,
        redis=redis,
        close=close,
    )
