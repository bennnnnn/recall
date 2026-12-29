"""A database or Redis that is down or slow answers 503 + Retry-After, not a bare 500.

Pool exhaustion (``sqlalchemy.exc.TimeoutError`` after ``pool_timeout``), a
statement or connect timeout, or a refused connection used to reach the
client as ``500 Internal Server Error`` (text/plain), which clients treat as
a bug rather than something to retry.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from redis import exceptions as redis_exc
from sqlalchemy import exc as sa_exc
from starlette.types import Receive, Scope, Send

from app.core.log_context import request_id_context
from app.core.request_id import refusal_code
from app.exceptions import RedisUnavailableError
from app.main import create_app


def _operational() -> Exception:
    return sa_exc.OperationalError("SELECT 1", {}, Exception("server closed the connection"))


def _interface() -> Exception:
    return sa_exc.InterfaceError("SELECT 1", {}, Exception("connection is closed"))


@pytest.mark.parametrize(
    "make_error, expected_status",
    [
        (lambda: sa_exc.TimeoutError("QueuePool limit of size 20 overflow 10 reached"), 503),
        (lambda: TimeoutError(), 503),
        (_operational, 503),
        (_interface, 503),
        (lambda: ConnectionRefusedError(111, "Connection refused"), 503),
        # redis-py's own errors, reaching a route that didn't map them itself.
        (lambda: redis_exc.ConnectionError("Error 111 connecting to redis:6379"), 503),
        (lambda: redis_exc.TimeoutError("Timeout reading from socket"), 503),
        (lambda: RedisUnavailableError(), 503),
        (lambda: RuntimeError("a real bug"), 500),
    ],
)
async def test_database_unavailable_maps_to_503(make_error, expected_status: int) -> None:
    app = create_app()

    async def boom() -> None:
        raise make_error()

    app.add_api_route("/__test/boom", boom, methods=["GET"])
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        response = await client.get("/__test/boom")
    assert response.status_code == expected_status
    if expected_status == 503:
        assert response.headers.get("retry-after") == "5"
        assert response.json() == {
            "detail": {
                "code": "unavailable",
                "message": "Service temporarily unavailable. Please retry shortly.",
            }
        }


async def test_a_redis_unavailable_message_reaches_the_client() -> None:
    """Same body the routes' own ``redis_unavailable_http_exception`` sends."""
    app = create_app()

    async def boom() -> None:
        raise RedisUnavailableError("Sign-in is unavailable right now.")

    app.add_api_route("/__test/redis", boom, methods=["GET"])
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        response = await client.get("/__test/redis")
    assert response.status_code == 503
    assert response.headers.get("retry-after") == "5"
    assert response.json() == {
        "detail": {"code": "unavailable", "message": "Sign-in is unavailable right now."}
    }


async def test_an_unhandled_error_keeps_its_request_id() -> None:
    """A 500 came with no id: not on the reply the phone reports, nor on the server's line with
    the traceback, which is written above the request-id middleware."""
    app = create_app()

    async def boom() -> None:
        raise RuntimeError("a real bug")

    app.add_api_route("/__test/boom", boom, methods=["GET"])
    seen: list[str | None] = []

    async def server(scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await app(scope, receive, send)
        except RuntimeError:
            seen.append(request_id_context.get())

    async with AsyncClient(transport=ASGITransport(app=server), base_url="http://t") as client:
        response = await client.get("/__test/boom", headers={"X-Request-ID": "r-1"})
    assert response.status_code == 500 and response.text == "Internal Server Error"
    assert response.headers["x-request-id"] == "r-1"
    assert seen == ["r-1"]


async def test_the_access_line_says_which_refusal(caplog: pytest.LogCaptureFixture) -> None:
    transport = ASGITransport(app=create_app(), raise_app_exceptions=False)
    with (
        caplog.at_level(logging.INFO, logger="app.http"),
        patch("app.core.rest_rate_limit.get_redis_client", return_value=object()),
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(side_effect=[True, False])),
    ):
        async with AsyncClient(transport=transport, base_url="http://t") as client:
            replies = [await client.get("/chats"), await client.get("/chats")]
    codes = [r.json()["detail"]["code"] for r in replies]
    lines = [r for r in caplog.records if r.name == "app.http"]
    # The second is refused by the rate limit, which no exception handler sees.
    assert codes[1] == "rate_limited"
    assert [getattr(line, "error_code", None) for line in lines] == codes


@pytest.mark.parametrize(
    "body",
    [b"", b"not json", b"[]", b'{"detail":"Not found"}', b'{"detail":{"code":"a b"}}'],
)
def test_a_reply_with_no_code_names_none(body: bytes) -> None:
    assert refusal_code(body) is None
