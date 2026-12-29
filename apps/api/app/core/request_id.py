"""Attach a request ID to every HTTP response for log correlation.

The client may supply an ``X-Request-ID`` header (on a WebSocket, also a
``request_id`` query parameter); we accept it only if it matches a strict
allowlist regex (``^[A-Za-z0-9_-]{1,64}$``) so a malicious or malformed value
cannot pollute logs (CRLF injection, log injection via long values, etc.).
Otherwise we generate a fresh UUID4.

The chosen ID is exposed to handlers via ``request.state.request_id`` and to
loggers via the ``request_id_context`` contextvar, which the logging
formatter picks up automatically.
"""

from __future__ import annotations

import json
import re
import time
from urllib.parse import parse_qs
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.client_version import app_version_context, client_app_version
from app.core.log_context import request_id_context
from app.core.logging import log_http_request

REQUEST_ID_HEADER = "X-Request-ID"

# Strict allowlist for client-supplied request IDs: alphanumerics, underscore,
# hyphen, 1-64 chars. Anything else (spaces, control chars, newlines, very
# long values) is rejected and a fresh UUID is generated instead -- this
# prevents log injection and keeps log lines readable.
_CLIENT_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def route_path(scope: Scope) -> str:
    """The matched route's template (``/memories/documents/{topic}``), else the raw path.

    The raw path can carry the user's own words: a memory area's slug is made from its name.
    """
    template = getattr(scope.get("route"), "path", None)
    return template if isinstance(template, str) else str(scope.get("path", ""))


_REFUSAL_CODE = re.compile(r"[a-z0-9_]{1,64}")


def refusal_code(body: bytes) -> str | None:
    """The ``code`` of a refusal's body (``{"detail": {"code": …}}``), for the access line: a
    409 or 429 alone could be any of several. Read from the reply, so every way of sending one
    has it: an exception handler's, the rate limit's, the version gate's, a route's own."""
    try:
        detail = json.loads(body)["detail"]
        code = detail["code"]
    except (ValueError, KeyError, TypeError):
        return None
    return code if isinstance(code, str) and _REFUSAL_CODE.fullmatch(code) else None


def client_request_id(scope: Scope) -> str | None:
    """The client's id: its header, or on a WebSocket a ``request_id`` query parameter,
    since a browser socket cannot set headers."""
    header = Headers(scope=scope).get(REQUEST_ID_HEADER)
    if header or scope["type"] != "websocket":
        return header
    query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
    values = query.get("request_id")
    return values[0] if values else None


def _normalize_request_id(raw: str | None) -> str:
    """Return a valid request ID, generating one if *raw* is missing/invalid."""
    if raw and _CLIENT_REQUEST_ID_RE.fullmatch(raw):
        return raw
    return str(uuid4())


class RequestIdMiddleware:
    """Pure ASGI, so WebSocket connections get a request id too (Starlette's
    ``BaseHTTPMiddleware`` passed them straight through), and the access line is written
    when the response has gone out, a stream included.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        request_id = _normalize_request_id(client_request_id(scope))
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_context.set(request_id)
        # Which app build asked (``client_version``): its logs say, and its turn can read it.
        version_token = app_version_context.set(client_app_version(scope))
        started = time.perf_counter()
        status_code = 500
        responding = crashed = False
        code: str | None = None

        async def send_with_id(message: Message) -> None:
            nonlocal status_code, responding, code
            if message["type"] == "http.response.start":
                responding = True
                status_code = int(message["status"])
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            elif status_code >= 400 and message["type"] == "http.response.body":
                code = code or refusal_code(message.get("body", b""))
            await send(message)

        try:
            await self.app(scope, receive, send_with_id if scope["type"] == "http" else send)
        except Exception:
            # The ids stay bound for the server's own line for it and Sentry's report, both
            # written above this, in the request's own task, which ends with it.
            crashed = True
            # Starlette's own 500 carries no id for the phone to report.
            if scope["type"] == "http" and not responding:
                await PlainTextResponse("Internal Server Error", status_code=500)(
                    scope, receive, send_with_id
                )
            raise
        finally:
            if scope["type"] == "http":
                log_http_request(
                    method=str(scope.get("method", "")),
                    path=route_path(scope),
                    status=status_code,
                    code=code,
                    duration_ms=round((time.perf_counter() - started) * 1000, 1),
                )
            if not crashed:
                app_version_context.reset(version_token)
                request_id_context.reset(token)
