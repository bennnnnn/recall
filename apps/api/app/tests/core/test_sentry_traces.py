"""Sentry traces carry none of what a user sent: built through the real SDK and integrations.

A traced request used to carry its JSON body (the Starlette integration attaches it to every
event, transactions included) and its query string, and ``before_send`` scrubbed only
errors. Here real FastAPI requests are traced at 100% with the options ``init_sentry`` passes,
and every envelope the SDK would upload (SDK 3 streams each span) is searched for the secrets
the requests held.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import pytest
import sentry_sdk
from fastapi import FastAPI, Request
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.httpx import HttpxIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration
from sentry_sdk.transport import Transport

import app.core.sentry as sentry_mod
from app.core.config import Settings


def _init_options(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What ``init_sentry`` passes to ``sentry_sdk.init``."""
    captured: dict[str, Any] = {}
    monkeypatch.setattr(sentry_mod, "_initialized", False)
    monkeypatch.setattr(sentry_sdk, "init", lambda **kwargs: captured.update(kwargs))
    sentry_mod.init_sentry(Settings(sentry_dsn="https://public@example.com/1"))
    return captured


def test_init_sentry_reads_no_body_and_scrubs_traces(monkeypatch: pytest.MonkeyPatch) -> None:
    options = _init_options(monkeypatch)
    assert options["max_request_body_size"] == "never"
    assert options["before_send_span"] is sentry_mod.before_send_span
    collection = options["data_collection"]
    # SDK 3 collects these by default; none may be on (send_default_pii=False under SDK 2).
    assert collection["user_info"] is False
    assert collection["http_bodies"] == []
    assert collection["gen_ai"] == {"inputs": False, "outputs": False}
    assert collection["stack_frame_variables"] is False
    assert collection["url_query_params"] == {"mode": "off"}
    assert collection["cookies"] == {"mode": "off"}
    assert collection["database_query_data"] is False


def _strings(value: Any) -> list[str]:
    """Every string anywhere inside an uploaded payload."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in _strings(item)]
    return []


def _secrets() -> dict[str, str]:
    # Built at runtime, so no source-context line can be what carries them.
    return {
        "message": "my bank pin is " + uuid4().hex,
        "refresh_token": "rt-" + uuid4().hex,
        "id_token": "eyJ" + uuid4().hex,
        "search": "divorce lawyer " + uuid4().hex,
        "link": f"https://private-{uuid4().hex}.example/diary",
        "compound": "compound" + uuid4().hex,
        # The user's IP, which proxies put in headers (Fly-Client-IP, X-Forwarded-For).
        "ip": "203.0.{}.{}".format(*uuid4().bytes[:2]),
        "session": "sess-" + uuid4().hex,
    }


def _app(outgoing: httpx.AsyncClient, secrets: dict[str, str]) -> FastAPI:
    app = FastAPI()

    @app.post("/chats/{chat_id}/stream")
    async def stream(chat_id: str, request: Request) -> dict[str, str]:
        body = await request.json()
        # An outgoing call whose path and query hold the user's words (PubChem, a preview).
        await outgoing.get(
            f"https://pubchem.example/rest/pug/compound/name/{secrets['compound']}/JSON",
            params={"q": body["content"]},
        )
        return {"ok": chat_id}

    @app.post("/auth/refresh")
    async def refresh(request: Request) -> dict[str, bool]:
        await request.json()
        return {"ok": True}

    @app.post("/auth/google")
    async def google(request: Request) -> dict[str, bool]:
        await request.json()
        return {"ok": True}

    @app.get("/search")
    async def search(q: str) -> dict[str, int]:
        return {"n": len(q)}

    @app.get("/link-preview")
    async def link_preview(url: str) -> dict[str, int]:
        await outgoing.get(url)
        return {"n": len(url)}

    @app.post("/boom")
    async def boom(request: Request) -> dict[str, bool]:
        body = await request.json()
        await outgoing.get(f"https://pubchem.example/name/{body['content']}")
        try:
            raise RuntimeError("boom")
        except RuntimeError:
            sentry_sdk.capture_exception()
        return {"ok": False}

    return app


@pytest.mark.asyncio
async def test_traced_requests_upload_no_body_token_or_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    options = _init_options(monkeypatch)
    envelopes: list[dict[str, Any]] = []

    class _Capture(Transport):
        def capture_envelope(self, envelope: Any) -> None:
            for item in envelope.items:
                if item.type in {"span", "event"}:
                    envelopes.append({"type": item.type, "payload": item.payload.json})

    client_options = {
        key: value for key, value in options.items() if key not in {"dsn", "integrations"}
    }
    client_options["traces_sample_rate"] = 1.0
    client = sentry_sdk.Client(
        dsn="https://public@example.com/1",
        transport=_Capture,
        default_integrations=False,
        auto_enabling_integrations=False,
        # The app's own, and three its SDK turns on by itself (auto-enabling is off here).
        integrations=[
            *options["integrations"],
            StarletteIntegration(),
            FastApiIntegration(),
            HttpxIntegration(),
        ],
        **client_options,
    )
    secrets = _secrets()
    outgoing = httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: httpx.Response(200)))
    app = _app(outgoing, secrets)

    with sentry_sdk.isolation_scope() as scope:
        scope.set_client(client)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://api.test") as api:
            replies = [
                await api.post(
                    "/chats/c1/stream",
                    json={"content": secrets["message"]},
                    headers={
                        "Fly-Client-IP": secrets["ip"],
                        "X-Forwarded-For": f"{secrets['ip']}, 10.0.0.1",
                        "X-Real-IP": secrets["ip"],
                        "Forwarded": f"for={secrets['ip']}",
                        "Cookie": f"session={secrets['session']}",
                    },
                ),
                await api.post("/auth/refresh", json={"refresh_token": secrets["refresh_token"]}),
                await api.post("/auth/google", json={"id_token": secrets["id_token"]}),
                await api.get("/search", params={"q": secrets["search"]}),
                await api.get("/link-preview", params={"url": secrets["link"]}),
                await api.post("/boom", json={"content": secrets["message"]}),
            ]
    await outgoing.aclose()
    client.flush(timeout=2)

    assert all(reply.status_code == 200 for reply in replies)
    kinds = [envelope["type"] for envelope in envelopes]
    segments = [
        span
        for envelope in envelopes
        if envelope["type"] == "span"
        for span in envelope["payload"]["items"]
        if span.get("is_segment")
    ]
    assert len(segments) == len(replies), kinds
    assert "event" in kinds
    uploaded = json.dumps(envelopes)
    for name, secret in secrets.items():
        assert secret not in uploaded, name
    for field in ("refresh_token", "id_token", "my bank pin", "divorce"):
        assert field not in uploaded
    # What a trace is for stays: the route, and the host an outgoing call went to.
    assert "/chats/{chat_id}/stream" in uploaded or "stream" in uploaded
    hosts = {urlsplit(text).hostname for text in _strings(envelopes) if "://" in text}
    assert any(host == "pubchem.example" for host in hosts), hosts


def test_outgoing_breadcrumb_keeps_only_its_host() -> None:
    crumb = {
        "type": "http",
        "category": "httplib",
        "data": {
            "url": "https://pubchem.example/compound/name/aspirin/JSON",
            "http.query": "q=secret",
            "http.fragment": "x",
            "http.method": "GET",
            "status_code": 200,
        },
    }
    out = sentry_mod.before_breadcrumb(crumb, {})
    assert out is not None
    assert out["data"] == {
        "url": "https://pubchem.example",
        "http.method": "GET",
        "status_code": 200,
    }


def _span(name: str, attributes: dict[str, Any]) -> Any:
    return {"trace_id": "t", "span_id": "s", "name": name, "attributes": attributes}


def test_redis_span_and_breadcrumb_keep_only_the_command() -> None:
    # A PubChem cache key holds the compound the user named.
    key = "pubchem:name:aspirin"
    # SDK 3's shapes: a command is op ``db.query`` (as SQL is), told apart by its system.
    redis = {"sentry.op": "db.query", "db.system.name": "redis"}
    spans = [
        _span(
            f"GET '{key}'",
            {
                **redis,
                "db.query.text": f"GET '{key}'",
                "db.redis.key": key,
                "db.operation.name": "GET",
            },
        ),
        _span("redis.pipeline.execute", {**redis, "redis.commands": [f"GET '{key}'"]}),
        _span(key, {"sentry.op": "cache.get", "cache.key": [key], "db.query.text": key}),
    ]
    out = [sentry_mod.before_send_span(span, {}) for span in spans]
    assert key not in json.dumps(out)
    assert [span["name"] for span in out] == ["GET", "redis.pipeline.execute", "cache.get"]
    assert out[0]["attributes"] == {**redis, "db.operation.name": "GET"}
    # A SQL span shares the op and keeps its statement (parameters are never recorded).
    sql = _span("SELECT 1", {"sentry.op": "db.query", "db.query.text": "SELECT 1"})
    assert sentry_mod.before_send_span(sql, {})["attributes"]["db.query.text"] == "SELECT 1"

    crumb = {
        "type": "redis",
        "category": "redis",
        "message": f"GET '{key}'",
        "data": {"redis.command": "GET", "redis.key": key},
    }
    scrubbed = sentry_mod.before_breadcrumb(crumb, {})
    assert scrubbed == {
        "type": "redis",
        "category": "redis",
        "message": "GET",
        "data": {"redis.command": "GET"},
    }


def test_spans_keep_no_query_body_or_secret_header() -> None:
    """The request's own span and an outgoing call's, as SDK 3 names their attributes."""
    server = _span(
        "/search",
        {
            "sentry.op": "http.server",
            "url.full": "http://api.test/search?q=divorce+lawyer",
            "url.query": "q=divorce+lawyer",
            "http.request.body.data": "{}",
            "http.request.header.authorization": ["Bearer rt-secret"],
            "http.request.header.cookie": ["session=1"],
            "http.request.header.user-agent": ["Recall/1"],
        },
    )
    client = _span(
        "GET https://pubchem.example/name/aspirin?q=aspirin",
        {
            "sentry.op": "http.client",
            "url.full": "https://pubchem.example/name/aspirin?q=aspirin",
            "url.query": "q=aspirin",
            "url.fragment": "x",
            "http.request.method": "GET",
        },
    )
    server_out = sentry_mod.before_send_span(server, {})
    client_out = sentry_mod.before_send_span(client, {})
    assert "divorce" not in json.dumps(server_out)
    assert "secret" not in json.dumps(server_out)
    assert server_out["attributes"]["url.full"] == "http://api.test/search"
    assert server_out["attributes"]["http.request.header.user-agent"] == ["Recall/1"]
    assert client_out["name"] == "GET https://pubchem.example"
    assert client_out["attributes"] == {
        "sentry.op": "http.client",
        "url.full": "https://pubchem.example",
        "http.request.method": "GET",
    }


async def test_real_redis_spans_upload_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Through the SDK's own Redis integration: no span, breadcrumb or event names the key."""
    import fakeredis
    from sentry_sdk.integrations.redis import RedisIntegration

    options = _init_options(monkeypatch)
    uploaded: list[Any] = []

    class _Capture(Transport):
        def capture_envelope(self, envelope: Any) -> None:
            uploaded.extend(item.payload.json for item in envelope.items)

    client_options = {
        key: value for key, value in options.items() if key not in {"dsn", "integrations"}
    }
    client_options["traces_sample_rate"] = 1.0
    client = sentry_sdk.Client(
        dsn="https://public@example.com/1",
        transport=_Capture,
        default_integrations=False,
        auto_enabling_integrations=False,
        integrations=[*options["integrations"], RedisIntegration()],
        **client_options,
    )
    key = f"pubchem:name:{uuid4().hex}"
    redis = fakeredis.FakeAsyncRedis()
    with sentry_sdk.isolation_scope() as scope:
        scope.set_client(client)
        with sentry_sdk.start_span(name="turn"):
            await redis.set(key, "1")
            await redis.get(key)
            async with redis.pipeline() as pipe:
                pipe.get(key)
                pipe.delete(key)
                await pipe.execute()
            sentry_sdk.capture_message("after redis", level="error")
    await redis.aclose()
    client.flush(timeout=2)

    spans = [span for item in uploaded for span in item.get("items") or []]
    names = sorted(span["name"] for span in spans)
    assert names == ["GET", "SET", "redis.pipeline.execute", "turn"], names
    assert any("breadcrumbs" in item for item in uploaded)
    assert key not in json.dumps(uploaded)
    assert key.split(":")[-1] not in json.dumps(uploaded)
