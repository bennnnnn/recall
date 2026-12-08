"""The saved to-dos read back as the reply to a question about them."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.modules.todos import reading
from app.modules.todos import repository as todos_repo


def test_a_read_back_lists_open_rows_by_time_then_the_done_ones() -> None:
    rows = [
        SimpleNamespace(
            content="Dentist",
            checked=False,
            due_at=datetime(2026, 10, 20, 12, 0, tzinfo=UTC),
            due_has_time=True,
            recurrence_rule=None,
            topic="Health",
        ),
        SimpleNamespace(content="Milk", checked=True, due_at=None, topic="General"),
    ]
    assert reading.format_reminder_reading(rows, "Africa/Nairobi") == (
        "Dentist — Tuesday, Oct 20, 3:00 PM · Health.\nDone: Milk."
    )
    assert reading.format_reminder_reading([], "UTC") == reading.EMPTY_READING


async def test_an_empty_list_says_so_with_the_to_do_button(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Live chat, 2026-12-07: "whats on my to do list" right after a reminder was asked for
    got "Nothing scheduled." alone; it now says the list is empty, under it the one way on."""
    monkeypatch.setattr(todos_repo, "list_for_user", AsyncMock(return_value=[]))
    reply = await reading.read_back(AsyncMock(), uuid4(), "UTC")
    assert reply == "Your to-do list is empty.\n\n```todo_link\n```"
    assert reading.format_reminder_reading([], "UTC") == reading.EMPTY_READING
