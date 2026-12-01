"""Spend-cap alerts: a log line and a Sentry event when today's spend reaches 50, 80 and
100 % of a cap, each level once per UTC day across every machine.

The caps tripped silently: the first sign of a runaway day was Free's chat answering
"at capacity" (pre-launch review B4). Each spend check already reads today's levels
(``spend.spend_stop``), so the alert rides on that read: no extra command until a level
is reached, then one ``SET NX`` per level and day for the whole fleet, and a process
remembers what it already raised, so a level costs each machine one command a day.

The caps: everyone's spend against Free's cap and Pro's hard cap; a user's own ceiling
only when it is reached (one event per user and day, by user id in the log line).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core import sentry
from app.core.spend_counter import MICRO_USD_PER_USD

logger = logging.getLogger(__name__)

ALERT_LEVELS_PERCENT: tuple[int, ...] = (50, 80, 100)
_ALERT_KEY_TTL_SECONDS = 60 * 60 * 48
# What this process already raised (or saw raised): (day, cap, level). Cleared each day.
_raised: set[tuple[str, str, int]] = set()
_raised_day: list[str] = [""]


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def reached_levels(spent_musd: int, cap_usd: float) -> list[int]:
    """The alert levels *spent_musd* has reached of *cap_usd* (none for no cap)."""
    if cap_usd <= 0:
        return []
    cap_musd = cap_usd * MICRO_USD_PER_USD
    return [level for level in ALERT_LEVELS_PERCENT if spent_musd * 100 >= cap_musd * level]


def _seen(day: str, cap: str, level: int) -> bool:
    if _raised_day[0] != day:
        _raised.clear()
        _raised_day[0] = day
    return (day, cap, level) in _raised


async def _raise_once(
    redis: Redis, day: str, cap: str, level: int, *, line: str, event: str
) -> None:
    """Raise one alert unless this process or another already did today: *line* to the
    log, *event* (no user id) to Sentry."""
    if _seen(day, cap, level):
        return
    try:
        first = await redis.set(
            f"spend_alert:{day}:{cap}:{level}", "1", nx=True, ex=_ALERT_KEY_TTL_SECONDS
        )
    except RedisError:
        # Best effort: the check this rides on has its own failure path (fail closed).
        logger.warning("Spend alert key not set cap=%s level=%s", cap, level, exc_info=True)
        return
    _raised.add((day, cap, level))
    if not first:
        return
    # A warning, not an error: the logging integration would send an error line to Sentry
    # as a second event, and as its bare template.
    logger.warning("Spend alert: %s", line)
    sentry.report_message(event, level="error" if level >= 100 else "warning")


async def note_global_spend(redis: Redis, spent_musd: int, caps: dict[str, float]) -> None:
    """Alert on each named cap (``free``, ``pro``) everyone's spend has reached a level of."""
    day = _today()
    for name, cap_usd in caps.items():
        for level in reached_levels(spent_musd, cap_usd):
            line = (
                f"today's spend ${spent_musd / MICRO_USD_PER_USD:.2f} reached {level}% of "
                f"the {name} cap ${cap_usd:.2f}"
            )
            event = f"Spend alert: {name} cap at {level}%"
            await _raise_once(redis, day, f"{name}_cap", level, line=line, event=event)


async def note_user_ceiling(
    redis: Redis, user_id: str, spent_musd: int, ceiling_usd: float
) -> None:
    """Alert once a day when one user reaches their own ceiling."""
    line = (
        f"user {user_id} reached their daily ceiling: ${spent_musd / MICRO_USD_PER_USD:.2f} "
        f"of ${ceiling_usd:.2f}"
    )
    event = "Spend alert: a user reached their daily ceiling"
    await _raise_once(redis, _today(), f"user:{user_id}", 100, line=line, event=event)
