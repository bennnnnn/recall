"""Whether the turn's prompt carries a photo the model sees: one rule, read by every pass.

A user message with a photo is a list of parts, one of them ``image_url``. The turn's own line
is the prompt's last user message; an earlier photo is put back into its own message.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


def _has_image(content: object) -> bool:
    return isinstance(content, list) and any(
        isinstance(part, dict) and part.get("type") == "image_url" for part in content
    )


def _user_contents(messages: Iterable[dict[str, Any]] | None) -> list[object]:
    return [message.get("content") for message in messages or () if message.get("role") == "user"]


def sends_a_photo(messages: Iterable[dict[str, Any]] | None) -> bool:
    """The turn's own line carries a photo."""
    contents = _user_contents(messages)
    return bool(contents) and _has_image(contents[-1])


def holds_a_photo(messages: Iterable[dict[str, Any]] | None) -> bool:
    """A user message in the prompt carries a photo: this turn's, or an earlier one put back."""
    return any(_has_image(content) for content in _user_contents(messages))
