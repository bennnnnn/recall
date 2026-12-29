"""The chat's rows a message answers: on a regenerate, without the reply being redone.

One rule, read by the turn's read (``decision.decided_turn``) and by the finalize passes that
ask what the message answered (``practice_asked_for``, ``practice_offer.practising``,
``quiz_check``; ``practice_asked`` reads the chat's stored replies by id): Lesson 1's card,
"b", then a regenerate of Lesson 2 was graded against Lesson 2's options (review of #2456).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any


def answered_window(ctx: Any) -> list[Any]:
    """``ctx``'s recent rows, the reply a regenerate redoes left out."""
    recent = list(getattr(ctx, "recent_messages", None) or [])
    backup = getattr(ctx, "regenerate_backup", None)
    redoing = getattr(backup, "message_id", None)
    if redoing is None:
        return recent
    return [message for message in recent if getattr(message, "id", None) != redoing]


def last_reply(messages: Sequence[Any]) -> str | None:
    """The newest assistant row's text in an oldest-first window."""
    for message in reversed(messages):
        if getattr(message, "role", None) == "assistant":
            content = getattr(message, "content", None)
            return content if isinstance(content, str) else None
    return None
