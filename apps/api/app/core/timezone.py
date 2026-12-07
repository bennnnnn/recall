"""Dependency-neutral timezone normalization."""

from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "UTC"


def resolve_timezone(tz: str | None) -> ZoneInfo:
    try:
        if not isinstance(tz, str):
            return ZoneInfo(DEFAULT_TIMEZONE)
        return ZoneInfo(tz.strip() or DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


def local_today(timezone: str | None) -> date:
    """Today on the user's clock."""
    return datetime.now(resolve_timezone(timezone)).date()
