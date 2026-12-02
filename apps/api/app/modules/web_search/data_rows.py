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
# How deep a payload is spelled out; deeper values are left out.
_MAX_DEPTH = 3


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
    if any(keys.get(key) for key in _FAILED):
        return False
    if any(key in keys and keys[key] is False for key in _SUCCEEDED):
        return False
    return any(
        key not in _ERROR_KEYS and item not in (None, "", [], {}) for key, item in keys.items()
    )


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
