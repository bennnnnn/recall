"""A to-do's checklist as it is stored: an ordered list of ``{"id", "content", "checked"}``.

The phone sends the whole list on every edit; a line it sends without an id is new and is
named here, and a line that keeps its id keeps it, so the phone can tell its lines apart
across saves. Ids are stored as text (JSONB has no UUID).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any
from uuid import uuid4


def stored_subtasks(items: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The checklist as the column holds it, in the order sent; each line without an id
    gets a new one. Content is already checked (``schemas.SubtaskIn``)."""
    return [
        {
            "id": str(item.get("id") or uuid4()),
            "content": str(item["content"]),
            "checked": bool(item.get("checked", False)),
        }
        for item in items
    ]


def unchecked(subtasks: Iterable[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    """The same lines, none ticked: a repeat's next occurrence starts its checklist over."""
    return [{**item, "checked": False} for item in subtasks or ()]
