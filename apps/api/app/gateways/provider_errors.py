"""A provider's error answer as its codes, for a log line.

An error body can repeat what was sent: a refused picture's prompt, the words to be read
aloud. A log keeps the codes the provider named the failure with, and none of its sentences.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

import httpx

# A code, never a sentence: "invalid_request_error", "session.audio.input", "400".
_CODE = re.compile(r"[\w.\-\[\]]{1,80}")
# The upstream's own name can have spaces, each word then a name's: "Google AI Studio".
_PROVIDER = re.compile(r"[\w.\-]{1,30}|[A-Z][\w.\-]{0,29}(?: [A-Z][\w.\-]{0,29}){1,3}")
_FIELDS = ("code", "type", "param", "error_type", "provider_name")


def error_codes(response: httpx.Response) -> str:
    """The codes in ``response``'s JSON error ("code=400 type=invalid_request_error"), or
    "none"."""
    try:
        body = response.json()
    except ValueError:
        return "none"
    error = _mapping(_mapping(body).get("error"))
    metadata = _mapping(error.get("metadata"))
    found = [
        f"{field}={value}"
        for layer in (error, metadata)
        for field in _FIELDS
        if isinstance(value := layer.get(field), (str, int))
        and (_PROVIDER if field == "provider_name" else _CODE).fullmatch(str(value))
    ]
    return " ".join(found) or "none"


def safe_code(value: object) -> str:
    """``value`` when it is a code, else "none"."""
    return value if isinstance(value, str) and _CODE.fullmatch(value) else "none"


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}
