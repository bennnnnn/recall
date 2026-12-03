"""How a money reply writes its numbers: sums, percents and dates."""

from __future__ import annotations

from datetime import date

from app.services.stem.school_rounding import money_amount


def money_text(value: float, currency: str = "") -> str:
    """``300000`` → ``300,000.00``; ``964.918`` → ``964.92``; in yen ``30,000,000``: the one
    money writer."""
    return money_amount(value, currency=currency)


def percent_text(value: float) -> str:
    """``6.270`` → ``6.27%``; ``1.0`` → ``1%``."""
    return f"{round(value, 3):g}%"


def day_text(day: date) -> str:
    """``2026-10-16`` → ``Oct 16, 2026``."""
    return f"{day:%b} {day.day}, {day.year}"
