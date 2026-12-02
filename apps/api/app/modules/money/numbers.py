"""How a money reply writes its numbers: sums, percents and dates."""

from __future__ import annotations

from datetime import date

from app.services.school_rounding import to_the_cent


def money_text(value: float) -> str:
    """``300000`` → ``300,000``; ``964.918`` → ``964.92``; a 5 rounds up (``to_the_cent``)."""
    rounded = to_the_cent(value)
    return f"{rounded:,.0f}" if rounded == rounded.to_integral() else f"{rounded:,.2f}"


def percent_text(value: float) -> str:
    """``6.270`` → ``6.27%``; ``1.0`` → ``1%``."""
    return f"{round(value, 3):g}%"


def day_text(day: date) -> str:
    """``2026-10-16`` → ``Oct 16, 2026``."""
    return f"{day:%b} {day.day}, {day.year}"
