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

# Keys an error payload is made of: with no other key, it holds no data.
_ERROR_KEYS = frozenset(
    {
        "error",
        "errors",
        "message",
        "detail",
        "details",
        "status",
        "code",
        "fault",
        "title",
        "type",
        "instance",
    }
)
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
    """A payload with something in it besides an error: a mapping with a key no error
    payload has, or a non-empty list."""
    value = payload(snippet)
    if isinstance(value, dict):
        return any(str(key).casefold() not in _ERROR_KEYS for key in value)
    return isinstance(value, list) and bool(value)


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
