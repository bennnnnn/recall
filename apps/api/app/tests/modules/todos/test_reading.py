"""The saved to-dos read back as the reply to a question about them."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from app.modules.todos import reading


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
    assert reading.format_reminder_reading([], "UTC") == "Nothing scheduled."
