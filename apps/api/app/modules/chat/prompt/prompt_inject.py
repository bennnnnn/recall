"""Shared prompt-message injection helpers."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any


def inject_before_last_user(messages: list[dict[str, str]], block: str) -> list[dict[str, str]]:
    """Insert a system block immediately before the last user message."""
    augmented = list(messages)
    insert_at = len(augmented)
    for index in range(len(augmented) - 1, -1, -1):
        if augmented[index].get("role") == "user":
            insert_at = index
            break
    augmented.insert(insert_at, {"role": "system", "content": block})
    return augmented


def with_note_in_user_line(
    messages: list[dict[str, Any]], *notes: str | None
) -> list[dict[str, Any]]:
    """``messages`` with the applicable notes, in brackets, at the end of the last user line: the one
    place Claude reads a note as this turn's. A system message after the history reaches it
    as the system prompt's: Claude Haiku 5.5 laid out 9 of 9 spoken replies beside a voice
    note asking for plain sentences there or at the top, and 0 of 12 with the note in the
    line, every layout and Emoji rule left in (live talk, 2026-12-18). Only the call carries it: the prompt kept (the read, the
    search's query, finalize) holds the user's own words."""
    note = " ".join(part for part in notes if part)
    if not note:
        return messages
    out = list(messages)
    for index in range(len(out) - 1, -1, -1):
        line = out[index]
        if line.get("role") != "user":
            continue
        content = line.get("content")
        if isinstance(content, str):
            out[index] = {**line, "content": f"{content}\n\n[{note}]"}
        elif isinstance(content, list):
            out[index] = {**line, "content": [*content, {"type": "text", "text": f"[{note}]"}]}
        return out
    return out


def append_after_history(messages: list[dict[str, str]], block: str) -> list[dict[str, str]]:
    """Add a system block after the history: just before the turn's own line when the
    prompt ends with it, else at the end, so it never splits an earlier question from
    its reply."""
    augmented = list(messages)
    at = len(augmented) - 1 if augmented and augmented[-1].get("role") == "user" else None
    augmented.insert(len(augmented) if at is None else at, {"role": "system", "content": block})
    return augmented


def conversation_turns(messages: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """A built prompt's user and assistant turns, in order.

    Its system messages are left out: the rules before the history, and the turn's
    context, contracts and results between the history and the user's line. A reader
    of the last exchange then finds the reply right before that line.
    """
    return [message for message in messages if message.get("role") in {"user", "assistant"}]
