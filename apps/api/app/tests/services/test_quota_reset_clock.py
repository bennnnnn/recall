"""A limit's message says when it renews on the user's own clock, not "midnight UTC"."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.services.quota.messages import (
    USER_SPEND_CAP_MESSAGE,
    reset_on_their_clock,
    said_on_their_clock,
)

# Monday 30 November 2026, 12:00 UTC: the reset is Tuesday 00:00 UTC.
_NOON = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("zone", "now", "said"),
    [
        # Later today on their clock: its time alone.
        ("America/New_York", _NOON, "7:00 PM"),
        # 8:30 PM in New York: 7 PM today is past, the reset is tomorrow's.
        ("America/New_York", datetime(2026, 12, 1, 1, 30, tzinfo=UTC), "Tue 7:00 PM"),
        ("Asia/Kolkata", _NOON, "Tue 5:30 AM"),
        ("Africa/Addis_Ababa", datetime(2026, 11, 30, 23, 0, tzinfo=UTC), "3:00 AM"),
        # No zone, UTC itself, or a name that is no zone: the server's own words.
        (None, _NOON, "midnight UTC"),
        ("UTC", _NOON, "midnight UTC"),
        ("Mars/Olympus", _NOON, "midnight UTC"),
    ],
)
def test_the_reset_is_said_on_the_users_clock(zone: str | None, now: datetime, said: str) -> None:
    assert reset_on_their_clock(zone, now) == said


def test_a_limit_message_names_the_users_reset() -> None:
    user = SimpleNamespace(timezone="America/Los_Angeles")
    said = said_on_their_clock(USER_SPEND_CAP_MESSAGE, user)  # type: ignore[arg-type]
    assert "UTC" not in said
    assert said.startswith("You've reached today's usage limit for your account. It resets after")
