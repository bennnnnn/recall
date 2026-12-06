"""A provider's content filter: the model's output (or the prompt) was withheld by a filter.

Alibaba, behind OpenRouter, answers some Qwen replies with a 403 ``data_inspection_failed``
("Output data may contain inappropriate content"), at the open or as an error chunk
partway through the stream; LiteLLM raises it as an ``APIError`` that carries the
provider's body. That is no bad request of ours and no sign the model is down: another
model answers the same request. ``is_content_filter`` reads the provider's structured
code first (the body, its ``metadata``, the upstream ``raw`` error), and the message text
only when no code names one.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator, Mapping
from typing import Any

from litellm.exceptions import ContentPolicyViolationError

logger = logging.getLogger(__name__)

# The codes and types a provider names a content filter by: Alibaba's
# ``data_inspection_failed``, OpenRouter's and OpenAI's ``content_policy_violation``,
# Azure's ``content_filter``.
FILTER_CODES = frozenset({"data_inspection_failed", "content_policy_violation", "content_filter"})
# The body fields (top level, or under ``metadata``) a code may sit in.
_CODE_FIELDS = ("code", "type", "error_type", "provider_code", "provider_error_code")
# Only when no structured code names a filter. OpenAI's own, through OpenRouter, comes as an
# ``invalid_request`` 400, partway through a stream too: "Invalid prompt: your prompt was
# flagged as potentially violating our usage policy" (gpt-6-luna, 2026-12-05, cut where
# the reply had begun writing out its own scratch work).
_FILTER_TEXT = re.compile(
    r"data_inspection_failed|content_policy_violation|may contain inappropriate content"
    r"|flagged as potentially violating our usage policy",
    re.IGNORECASE,
)
# How far down an exception's ``__cause__`` chain it is read.
_CHAIN_DEPTH = 4


def _chain(exc: BaseException) -> Iterator[BaseException]:
    """The error and what it was raised ``from``. Never the implicit ``__context__``: a
    backup's failure raised while handling the primary's filter is not a filter."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen and len(seen) < _CHAIN_DEPTH:
        seen.add(id(current))
        yield current
        current = current.__cause__


def _as_mapping(value: object) -> Mapping[str, Any] | None:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    return value if isinstance(value, Mapping) else None


def _response_body(exc: BaseException) -> Mapping[str, Any] | None:
    """The JSON body of an HTTP error that kept its response (httpx), if it reads."""
    response = getattr(exc, "response", None)
    reader = getattr(response, "json", None)
    if not callable(reader):
        return None
    try:
        return _as_mapping(reader())
    except (ValueError, RuntimeError):  # not JSON, or a stream never read (httpx.StreamError)
        return None


def _bodies(body: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
    """The body, its ``error`` object, its ``metadata`` and the upstream ``raw`` error."""
    error = _as_mapping(body.get("error"))
    for layer in (body, error):
        if layer is None:
            continue
        yield layer
        metadata = _as_mapping(layer.get("metadata"))
        if metadata is None:
            continue
        yield metadata
        raw = _as_mapping(metadata.get("raw"))
        if raw is not None:
            yield from _bodies(raw)


def _names_filter(body: Mapping[str, Any]) -> bool:
    return any(
        isinstance(code := layer.get(name), str) and code.lower() in FILTER_CODES
        for layer in _bodies(body)
        for name in _CODE_FIELDS
    )


def is_content_filter(exc: BaseException) -> bool:
    """The provider withheld the reply with a content filter (see the module note)."""
    for link in _chain(exc):
        if isinstance(link, ContentPolicyViolationError):
            return True
        for code in (getattr(link, "code", None), getattr(link, "type", None)):
            if isinstance(code, str) and code.lower() in FILTER_CODES:
                return True
        body = _as_mapping(getattr(link, "body", None)) or _response_body(link)
        if body is not None and _names_filter(body):
            return True
    return any(_FILTER_TEXT.search(_message(link)) for link in _chain(exc) if _may_filter(link))


def _may_filter(exc: BaseException) -> bool:
    """A filter answers with a 4xx (or, mid-stream, with no status at all); a rate limit,
    a timeout or a server error is never read as one from its text."""
    status = getattr(exc, "status_code", None)
    if not isinstance(status, int):
        return True
    return 400 <= status < 500 and status not in (408, 429)


def _message(exc: BaseException) -> str:
    """The provider's message (LiteLLM's ``message``), else the error's text."""
    message = getattr(exc, "message", None)
    return message if isinstance(message, str) else str(exc)


def filtered(exc: BaseException | None, alias: str, call: str) -> bool:
    """Whether ``exc`` is a content filter, logged (``log_filtered``) when it is."""
    if exc is None or not is_content_filter(exc):
        return False
    log_filtered(alias, call)
    return True


def log_filtered(alias: str, call: str, outcome: str = "") -> None:
    """The line each content filter leaves, at WARNING (no traceback, no error report), so
    the logs count them: ``provider_content_filter alias=… call=… [outcome=…]``."""
    tail = f" outcome={outcome}" if outcome else ""
    logger.warning("provider_content_filter alias=%s call=%s%s", alias, call, tail)
