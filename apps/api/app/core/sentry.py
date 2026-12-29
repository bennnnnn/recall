"""Optional Sentry error reporting, and the never-raising report helpers.

``report_breadcrumb``, ``report_message`` and ``report_exception`` are how
infrastructure records something for Sentry from a best-effort path (a job
that could not be enqueued, a provider that failed). They import the SDK at
call time and swallow any failure: reporting must never break the caller,
and they are no-ops when the SDK is absent or not initialized.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Mapping
from types import ModuleType
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urlsplit

from app.core.config import Settings
from app.core.log_context import current_log_ids, request_id_context

if TYPE_CHECKING:
    from sentry_sdk.types import DataCollectionUserOptions, Event, Hint, SpanJSON

logger = logging.getLogger(__name__)
_initialized = False

# Client hangups are not application errors — they dominate the stream if
# captured at 100%. Keep real exceptions at full sample rate.
_IGNORED_EXC_TYPES = frozenset({"WebSocketDisconnect", "ClientDisconnect"})

_SENSITIVE_HEADER_NAMES = frozenset(
    {
        "authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "x-forwarded-authorization",
    }
)


def _exception_type_names(event: Event) -> list[str]:
    raw_exc = event.get("exception") or {}
    values = raw_exc.get("values") if isinstance(raw_exc, dict) else None
    names: list[str] = []
    for item in values or []:
        if isinstance(item, dict) and item.get("type"):
            names.append(str(item["type"]))
    return names


def _is_ignored(event: Event, hint: Hint) -> bool:
    exc_info = hint.get("exc_info") if isinstance(hint, dict) else None
    if exc_info and getattr(exc_info[0], "__name__", "") in _IGNORED_EXC_TYPES:
        return True
    return any(name in _IGNORED_EXC_TYPES for name in _exception_type_names(event))


def _scrub_headers(headers: object) -> None:
    if not isinstance(headers, dict):
        return
    for key in list(headers):
        if str(key).lower() in _SENSITIVE_HEADER_NAMES:
            headers[key] = "[REDACTED]"


def _scrub_request(request: object) -> None:
    """Drop bodies and secrets. Chat POSTs must never reach Sentry."""
    if not isinstance(request, dict):
        return
    request.pop("data", None)
    request.pop("cookies", None)
    request["query_string"] = ""
    _scrub_headers(request.get("headers"))
    env = request.get("env")
    if isinstance(env, dict):
        for key in list(env):
            lowered = str(key).lower()
            if lowered in {"http_authorization", "http_cookie"}:
                env[key] = "[REDACTED]"


# Errors can quote what they choked on; keep the start, which says what broke.
_MAX_ERROR_TEXT = 300


def _capped(text: object) -> object:
    if not isinstance(text, str) or len(text) <= _MAX_ERROR_TEXT:
        return text
    return f"{text[:_MAX_ERROR_TEXT]}…"


def _scrub_log_entry(event: Event) -> None:
    """A logged error keeps its template: the arguments are what the user wrote."""
    entry = event.get("logentry")
    if isinstance(entry, dict):
        entry.pop("params", None)
        entry["formatted"] = entry.get("message", "")
    event.pop("extra", None)
    exceptions = event.get("exception")
    values = exceptions.get("values") if isinstance(exceptions, dict) else None
    for value in values or []:
        if isinstance(value, dict) and "value" in value:
            value["value"] = _capped(value["value"])


def _origin(url: object) -> str:
    """Scheme and host of a URL: its path and query can be what the user wrote (a PubChem
    name, a link to preview, a search)."""
    parts = urlsplit(url) if isinstance(url, str) else None
    if parts is None or not parts.hostname:
        return "[Filtered]"
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{parts.hostname}{port}"


def _without_query(url: str) -> str:
    """A URL without its query or fragment: what follows ``?`` can be what the user wrote."""
    return url.split("#", 1)[0].split("?", 1)[0]


# Where SDK 2 and 3 write a URL's query and fragment (3 renamed them, ``url.query``).
_QUERY_FIELDS = ("http.query", "http.fragment", "url.query", "url.fragment")


def _scrub_outgoing_data(data: object) -> None:
    """An outgoing call's span or breadcrumb data keeps its method, status and host."""
    if not isinstance(data, dict):
        return
    for key in _QUERY_FIELDS:
        data.pop(key, None)
    for key in ("url", "url.full", "http.url"):
        if key in data:
            data[key] = _origin(data[key])


# Where the Redis integration writes a key: a key can be built from the user's words
# (``pubchem:name:<compound>``), so a Redis span or breadcrumb keeps only its command.
_REDIS_KEY_FIELDS = ("redis.key", "db.redis.key", "redis.commands", "cache.key")


def _drop_redis_keys(*fields: object) -> None:
    for found in fields:
        if isinstance(found, dict):
            for key in _REDIS_KEY_FIELDS:
                found.pop(key, None)


def _is_redis_span(op: str, attributes: dict[str, Any]) -> bool:
    """SDK 3 gives a Redis command the op ``db.query``, which SQL spans share; only its
    ``db.system.name`` tells them apart. A cache span (``cache.get``) names its key too."""
    return attributes.get("db.system.name") == "redis" or op.startswith(("db.redis", "cache."))


def _scrub_redis_span(span: SpanJSON, op: str, attributes: dict[str, Any]) -> None:
    """Name the span after its command and drop every place SDK 3 writes the key: the
    span's own name (``GET 'pubchem:name:aspirin'``), ``db.query.text``, ``db.redis.key``."""
    name = str(span.get("name") or "")
    command = attributes.get("db.operation.name") or name.split(" ", 1)[0]
    span["name"] = op if op.startswith("cache.") else str(command)
    attributes.pop("db.query.text", None)
    _drop_redis_keys(attributes)


def _scrub_header_attributes(attributes: dict[str, Any]) -> None:
    """A request header recorded on a span (``http.request.header.<name>``) loses a secret."""
    for key in list(attributes):
        name = key.removeprefix("http.request.header.")
        if name != key and name.lower() in _SENSITIVE_HEADER_NAMES:
            attributes[key] = "[REDACTED]"


def before_send_span(span: SpanJSON, hint: Hint) -> SpanJSON:
    """A span gets the error path's scrub before upload: an outgoing HTTP span names only
    its host, a Redis span only its command, and no span keeps a body, a query or a secret
    header. SDK 3 streams each span on its own (its 2.x trace event and
    ``before_send_transaction`` are gone); ``data_collection`` already leaves most of this
    out, and this holds whatever an integration attaches anyway."""
    attributes = span.get("attributes")
    if not isinstance(attributes, dict):
        return span
    op = str(attributes.get("sentry.op") or "")
    name = str(span.get("name") or "")
    if op.startswith("http.client"):
        method, _, url = name.partition(" ")
        span["name"] = f"{method} {_origin(url)}" if url else method
        _scrub_outgoing_data(attributes)
    elif _is_redis_span(op, attributes):
        _scrub_redis_span(span, op, attributes)
    else:
        for key in _QUERY_FIELDS:
            attributes.pop(key, None)
        for key in ("url", "url.full", "http.url"):
            if isinstance(value := attributes.get(key), str):
                attributes[key] = _without_query(value)
    attributes.pop("http.request.body.data", None)
    _scrub_header_attributes(attributes)
    return span


def before_breadcrumb(crumb: dict[str, Any], hint: Hint) -> dict[str, Any] | None:
    """A log line becomes a breadcrumb as its template, without its arguments or extras;
    an outgoing HTTP call keeps its method, status and host, a Redis call its command."""
    record = hint.get("log_record") if isinstance(hint, dict) else None
    if isinstance(record, logging.LogRecord):
        crumb["message"] = str(record.msg)
        crumb["data"] = {}
    if crumb.get("type") == "http" or crumb.get("category") == "httplib":
        _scrub_outgoing_data(crumb.get("data"))
    if crumb.get("category") == "redis":
        crumb["message"] = str(crumb.get("message") or "").split(" ", 1)[0]
        _drop_redis_keys(crumb.get("data"))
    return crumb


def before_send(event: Event, hint: Hint) -> Event | None:
    """Filter noise and strip request bodies, auth headers and logged arguments before upload."""
    if _is_ignored(event, hint):
        return None
    _scrub_request(event.get("request"))
    _scrub_log_entry(event)
    ids = current_log_ids()
    if rid := request_id_context.get():
        ids["request_id"] = rid
    if ids:
        tags = event.setdefault("tags", {})
        if isinstance(tags, dict):
            tags.update(ids)
    return event


Level = Literal["debug", "info", "warning", "error", "fatal"]


def _send(what: str, call: Callable[[ModuleType], object]) -> None:
    try:
        import sentry_sdk

        call(sentry_sdk)
    except Exception:  # never raise into the caller: reporting is best-effort
        logger.debug("Sentry %s not sent", what, exc_info=True)


def report_breadcrumb(
    category: str, message: str, *, level: Level, data: Mapping[str, object]
) -> None:
    _send(
        "breadcrumb",
        lambda sdk: sdk.add_breadcrumb(category=category, message=message, level=level, data=data),
    )


def report_message(message: str, *, level: Level) -> None:
    _send("message", lambda sdk: sdk.capture_message(message, level=level))


def report_exception(message: str) -> None:
    """Capture a synthetic exception named ``message`` (a failure with no traceback to send)."""
    _send("exception", lambda sdk: sdk.capture_exception(Exception(message)))


# SDK 3's ``data_collection`` replaced ``send_default_pii`` and collects more by default
# (the user, model prompts and replies, bodies, queries, frame variables). Everything a
# user wrote or who they are stays off: what ``send_default_pii=False`` and
# ``include_local_variables=False`` kept out under SDK 2. Frame locals hold prompts,
# transcripts, memory text and tokens; LiteLLM's integration would send every prompt.
_HEADER_TERMS = ["cookie", "forwarded", "-ip", "remote-", "via", "-user"]
DATA_COLLECTION: DataCollectionUserOptions = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "denylist", "terms": _HEADER_TERMS}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "graphql": {"document": False, "variables": False},
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}


def integrations() -> list[Any]:
    """The logging integration, as SDK 2 turned it on by itself and SDK 3 no longer does: an
    ERROR line (``logger.exception`` on a best-effort path) is an event, an INFO line a
    breadcrumb, both through the scrubs above. Sentry Logs (``level``, on by default in
    SDK 3) stays off: it uploads each line formatted, with its arguments."""
    from sentry_sdk.integrations.logging import LoggingIntegration

    return [
        LoggingIntegration(level=None, event_level=logging.ERROR, breadcrumb_level=logging.INFO)
    ]


def init_sentry(settings: Settings) -> None:
    global _initialized
    if _initialized or not settings.sentry_dsn.strip():
        return
    try:
        import sentry_sdk
    except ImportError:
        logger.warning("sentry-sdk not installed; skipping Sentry init")
        return

    sentry_sdk.init(
        dsn=settings.sentry_dsn.strip(),
        environment=settings.environment,
        # Which deploy an error began with: Fly names the running image, its tag the commit.
        release=os.environ.get("FLY_IMAGE_REF", "").rpartition(":")[2] or None,
        # One request in ten is traced (``sentry_traces_sample_rate``). A span carries the
        # request like an error does, so it gets the same scrub, and no integration reads a
        # body: chat messages, tokens and search words never reach Sentry. The FastAPI and
        # Starlette integrations turn on by themselves; SDK 3 names a request's span after
        # its route pattern (its ``transaction_style`` is gone).
        traces_sample_rate=settings.sentry_traces_sample_rate,
        max_request_body_size="never",
        data_collection=DATA_COLLECTION,
        integrations=integrations(),
        before_send=before_send,
        before_send_span=before_send_span,
        before_breadcrumb=before_breadcrumb,
        ignore_errors=list(_IGNORED_EXC_TYPES),
    )
    _initialized = True
    logger.info("Sentry initialized for environment=%s", settings.environment)
