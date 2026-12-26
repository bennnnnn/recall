"""A search result whose page is a data payload, read as data, not dropped as an error.

Tavily answers a weather question ("Denver weather today") with a live row from
weatherapi.com whose content is JSON: the place, the local time and the current
conditions. Every JSON snippet was taken for an error page (``source_quality``), so the row
was dropped and the reply, left with last February's monthly pages, said it couldn't find
today's forecast (QA walk, 2026-12-02). A payload is an error only when it holds nothing but
an error ("{'error': {'code': 2007, ...}}", ``{"message": "Unauthorized"}``); one that holds
data is content, and the reply and the source chip read it as plain lines.
"""

from __future__ import annotations

import ast
import json
from typing import Any

# Keys an error payload is made of: with no other key that holds a value, it holds no data.
# The shapes services answer an error with: {"cod": 401, "message": ...} (OpenWeatherMap),
# {"timestamp", "status", "error", "path"} (Spring), {"ok": false, "error": ...},
# {"statusCode": 404, "message": ...}, {"errors": [...], "data": null} (GraphQL).
_ERROR_KEYS = frozenset(
    {
        "error", "errors", "message", "msg", "detail", "details", "status", "statuscode",
        "status_code", "code", "cod", "error_code", "errorcode", "fault", "title", "type",
        "instance", "success", "ok", "timestamp", "path", "request_id", "requestid",
        "trace_id", "traceid", "documentation_url", "exception", "file", "line", "trace",
        "stack",
    }
)  # fmt: skip
# A key whose truthy value says the payload is an error, whatever else it holds.
_FAILED = frozenset({"error", "errors", "fault"})
# A key whose false value says the same ({"success": false, ...}).
_SUCCEEDED = frozenset({"success", "ok"})
# How deep a payload is read and spelled out; deeper values are left out. A forecast row
# keeps its day's values five levels down (forecast, forecastday, the day, its fields).
_MAX_DEPTH = 6
# A status that says the call failed: an HTTP error code, or words that say so.
_FAILED_STATUS_WORDS = frozenset({"error", "fail", "failed", "failure"})
_FIRST_ERROR_CODE = 400
_PAST_ERROR_CODES = 600


def payload(snippet: str) -> Any | None:
    """The JSON (or Python-literal) value a snippet is, or None when it is no such value:
    not one, or cut off by the snippet's length."""
    text = snippet.strip()
    if not text.startswith(("{", "[")):
        return None
    try:
        return json.loads(text)
    except ValueError:
        pass
    try:
        # An error page printed by Python ("{'error': {...}}"): a literal, never code.
        return ast.literal_eval(text)
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        return None


def holds_data(snippet: str) -> bool:
    """A payload with data in it: no error said, and a value under a key no error payload
    has (a list: an item that holds data)."""
    return _holds_data(payload(snippet))


def _holds_data(value: Any, depth: int = 0) -> bool:
    # A payload nested past this is no data row (and would recurse without end).
    if depth > _MAX_DEPTH:
        return False
    if isinstance(value, list):
        return any(_holds_data(item, depth + 1) for item in value)
    if not isinstance(value, dict):
        return value not in (None, "")
    keys = {str(key).casefold(): item for key, item in value.items()}
    if _failed(keys):
        return False
    return any(not _error_key(key) and item not in (None, "", [], {}) for key, item in keys.items())


def says_failed(text: str) -> bool:
    """A whole JSON text that says a call failed. Its keys alone tell nothing: a lesson has a
    "title" and a "path" too."""
    value = payload(text)
    items = value if isinstance(value, list) else [value]
    return bool(items) and all(
        isinstance(item, dict) and _failed({str(k).casefold(): v for k, v in item.items()})
        for item in items
    )


def _failed(keys: dict[str, Any]) -> bool:
    """An error named, a status that failed, or a success denied."""
    return (
        any(keys.get(key) for key in _FAILED)
        or _failed_status(keys)
        or any(keys.get(key) is False for key in _SUCCEEDED)
    )


def _error_key(key: str) -> bool:
    """A key error payloads carry: a listed one, or one that names an error or exception
    (ASP.NET's "ExceptionMessage", "error_description")."""
    return key in _ERROR_KEYS or "error" in key or "exception" in key


def _failed_status(keys: dict[str, Any]) -> bool:
    """A status or code that says the call failed: 404, "429", "error", "fail"."""
    for key in ("status", "statuscode", "status_code", "code", "cod"):
        found = keys.get(key)
        if isinstance(found, str) and found.strip().casefold() in _FAILED_STATUS_WORDS:
            return True
        number = found if isinstance(found, int) else None
        if isinstance(found, str) and found.strip().isdigit():
            number = int(found.strip())
        if number is not None and _FIRST_ERROR_CODE <= number < _PAST_ERROR_CODES:
            return True
    return False


def readable(snippet: str) -> str:
    """A data payload as plain lines ("current: temp_c 4.4, condition Overcast"); any other
    snippet as it is."""
    value = payload(snippet)
    if not isinstance(value, dict | list) or not holds_data(snippet):
        return snippet
    if isinstance(value, list):
        return "\n".join(_spelled(item, 1) for item in value)
    return "\n".join(f"{key}: {_spelled(item, 1)}" for key, item in value.items())


def _spelled(value: Any, depth: int) -> str:
    if isinstance(value, dict):
        if depth >= _MAX_DEPTH:
            return "…"
        return ", ".join(f"{key} {_spelled(item, depth + 1)}" for key, item in value.items())
    if isinstance(value, list):
        if depth >= _MAX_DEPTH:
            return "…"
        return "; ".join(_spelled(item, depth + 1) for item in value)
    return str(value)
