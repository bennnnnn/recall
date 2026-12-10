"""Carry-over to a new account for the same sign-in or email address.

Counters are keyed by user id, so deleting an account and signing up again
with the same Google/Apple login, or on the same address, would start every cap
from zero. Account delete reads today's counters (the day's dollars among them) and
the current live talk cycle's seconds; the new account's counters are raised to them
(modules/account/quota_carryover.py).
"""

from uuid import UUID

from pydantic import BaseModel, NonNegativeInt
from redis.asyncio import Redis

from app.core.spend_counter import USER_SPEND_PREFIX
from app.services.quota.counters import COUNTERS, DAILY_TTL, daily_key, raise_counter, utc_today
from app.services.quota.live_talk import MONTHLY_TTL, live_talk_cycle_key, utc_month

# The token budget's prefix, the day's dollars, then every per-feature daily cap's.
DAILY_COUNTER_PREFIXES: tuple[str, ...] = (
    "usage",
    USER_SPEND_PREFIX,
    *(spec.prefix for spec in COUNTERS.values()),
)


class CarriedUsage(BaseModel):
    """One account's used counters for one UTC day, and its live talk cycle's seconds
    (the cycle's id: a billing month's, a trial's or a UTC month)."""

    day: str
    live_talk_cycle: str
    daily: dict[str, NonNegativeInt] = {}
    live_talk_seconds: NonNegativeInt = 0

    def is_empty(self) -> bool:
        return not any(self.daily.values()) and self.live_talk_seconds <= 0


def _counter_value(raw: object) -> int:
    try:
        return max(0, int(str(raw))) if raw is not None else 0
    except ValueError:
        return 0


async def read_carried_usage(
    redis: Redis, user_id: UUID, *, live_talk_cycle: str | None = None
) -> CarriedUsage:
    """Today's daily counters and the live talk cycle's seconds for *user_id* (the
    account's current cycle, ``live_talk.live_talk_cycle``; default this UTC month)."""
    day = utc_today()
    cycle = live_talk_cycle or utc_month()
    keys = [daily_key(prefix, user_id, day) for prefix in DAILY_COUNTER_PREFIXES]
    keys.append(live_talk_cycle_key(user_id, cycle))
    values = [_counter_value(raw) for raw in await redis.mget(keys)]
    daily = {
        prefix: used
        for prefix, used in zip(DAILY_COUNTER_PREFIXES, values[:-1], strict=True)
        if used > 0
    }
    return CarriedUsage(
        day=day.isoformat(), live_talk_cycle=cycle, daily=daily, live_talk_seconds=values[-1]
    )


async def apply_carried_usage(redis: Redis, user_id: UUID, carried: CarriedUsage) -> None:
    """Raise *user_id*'s counters to what was carried: max(existing, carried).

    Daily counters only on the same UTC day; anything older has already reset. Live talk
    goes to the carried cycle itself: a subscription the new account takes over (a store
    transfer) is in that same billing month, and a cycle never read again just expires.
    Raise-only, like the DB usage heal, so neither can lower the other.
    """
    day = utc_today()
    if carried.day == day.isoformat():
        for prefix, used in carried.daily.items():
            if prefix in DAILY_COUNTER_PREFIXES and used > 0:
                await raise_counter(redis, daily_key(prefix, user_id, day), used, ttl=DAILY_TTL)
    if carried.live_talk_seconds > 0:
        await raise_counter(
            redis,
            live_talk_cycle_key(user_id, carried.live_talk_cycle),
            carried.live_talk_seconds,
            ttl=MONTHLY_TTL,
        )


async def reset_daily_counters(redis: Redis, user_id: UUID) -> None:
    """Every one of today's counters for *user_id* back to none, the day's dollars among them
    (the development reset: an eval resetting only tokens and messages stopped at the
    account's own dollar ceiling, banter eval, 2026-12-10)."""
    day = utc_today()
    await redis.delete(*(daily_key(prefix, user_id, day) for prefix in DAILY_COUNTER_PREFIXES))
