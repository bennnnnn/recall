"""Live talk minutes: an allowance per billing month, counted from the call's audio.

The allowance counts per *cycle*: a billing month that starts on the day the account's
paid period started (``users.plan_period_started_at``, from RevenueCat; every month of a
yearly plan too), a free trial as one cycle of its own with its trial minutes, or the UTC
calendar month for an account the store named no period for (owner, 2026-11-30; it was
the calendar month for everyone, so a plan bought on the 30th had two allowances in two
days).

Live talk runs on the server (``modules/speech/live_socket.py``): the phone sends each
spoken turn, the server transcribes it, answers with the chat's own turn and speaks the
reply. So the server knows each turn's audio, and charges it as the turn ends
(``charge_live_talk_seconds``): the user's speech plus the reply spoken. Silence between
turns and the time a reply takes to start are not charged. A turn is refused once nothing is
left (``live_talk_seconds_left``); the turn that crosses the line is charged only up to it.
What a call costs (transcription, the chat turn, the voice) is counted with every other
call's spend, so the user's ceiling and the plan's cap apply to it as to a typed turn.
"""

import calendar
import logging
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.redis_counters import incr_with_ttl
from app.exceptions import RedisUnavailableError
from app.models.orm import User
from app.modules.billing.entitlements import is_paid, live_talk_minutes

logger = logging.getLogger(__name__)

# A cycle's counter outlives a month, then expires.
MONTHLY_TTL = 60 * 60 * 24 * 40


def utc_month(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("%Y-%m")


def next_month_start(now: datetime | None = None) -> datetime:
    current = now or datetime.now(UTC)
    if current.month == 12:
        return datetime(current.year + 1, 1, 1, tzinfo=UTC)
    return datetime(current.year, current.month + 1, 1, tzinfo=UTC)


def add_months(moment: datetime, months: int) -> datetime:
    """*moment* *months* later, on the same day of the month or the month's last day."""
    index = moment.month - 1 + months
    year, month = moment.year + index // 12, index % 12 + 1
    day = min(moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day)


@dataclass(frozen=True, slots=True)
class LiveTalkCycle:
    """The span one live talk allowance covers: its counter's id, the seconds it allows,
    and when the next one starts (None for a trial, which ends with the trial)."""

    id: str
    allowance_seconds: int
    resets_at: datetime | None


def live_talk_cycle(user: User, settings: Settings, now: datetime | None = None) -> LiveTalkCycle:
    """*user*'s live talk cycle at *now*: the billing month, the trial, or the UTC month."""
    current = now or datetime.now(UTC)
    started = user.plan_period_started_at if is_paid(user) else None
    if not isinstance(started, datetime):
        started = None
    trial = user.plan_trial is True and started is not None
    seconds = live_talk_minutes(user, settings, trial=trial) * 60
    if started is None:
        return LiveTalkCycle(utc_month(current), seconds, next_month_start(current))
    anchor = started if started.tzinfo is not None else started.replace(tzinfo=UTC)
    if trial:
        return LiveTalkCycle(f"t{int(anchor.timestamp())}", seconds, None)
    months = max(0, (current.year - anchor.year) * 12 + current.month - anchor.month)
    if months and add_months(anchor, months) > current:
        months -= 1
    begins = add_months(anchor, months)
    return LiveTalkCycle(f"p{int(begins.timestamp())}", seconds, add_months(anchor, months + 1))


def live_talk_cycle_key(user_id: UUID, cycle: str) -> str:
    return f"livetalk_sec:{user_id}:{cycle}"


async def live_talk_used_seconds(redis: Redis, user_id: UUID, *, cycle: str | None = None) -> int:
    """Seconds used of *cycle* (default: this UTC month, an account with no paid period)."""
    value = await redis.get(live_talk_cycle_key(user_id, cycle or utc_month()))
    return max(0, int(value or 0))


async def live_talk_seconds_left(redis: Redis, user_id: UUID, cycle: LiveTalkCycle) -> int:
    """Seconds of *cycle*'s allowance not yet used."""
    used = await live_talk_used_seconds(redis, user_id, cycle=cycle.id)
    return max(0, cycle.allowance_seconds - used)


async def charge_live_talk_seconds(
    redis: Redis, user_id: UUID, cycle: LiveTalkCycle, seconds: float
) -> int:
    """Charge a turn's audio to *cycle*, never past its allowance; returns the seconds now
    left. Rounded up to a whole second, as the minutes are counted."""
    charge = math.ceil(max(0.0, seconds))
    key = live_talk_cycle_key(user_id, cycle.id)
    try:
        if charge > 0:
            total = await incr_with_ttl(redis, key, charge, MONTHLY_TTL)
            if total > cycle.allowance_seconds:
                # Two turns at once may both land past it: the cycle holds at the allowance.
                await redis.incrby(key, -min(charge, total - cycle.allowance_seconds))
                total = cycle.allowance_seconds
        else:
            total = int(await redis.get(key) or 0)
    except RedisError as exc:
        logger.warning("Live talk charge failed; Redis unavailable user=%s", user_id)
        raise RedisUnavailableError() from exc
    return max(0, cycle.allowance_seconds - total)


async def refund_live_talk_seconds(
    redis: Redis, user_id: UUID, cycle: LiveTalkCycle, seconds: float
) -> None:
    """Give back reply voice a turn charged that never played (the user cut the reply off
    after it was charged). Whole seconds, rounded down, never below nothing used; best-effort,
    so an interrupt never fails on it."""
    back = math.floor(max(0.0, seconds))
    if back <= 0:
        return
    key = live_talk_cycle_key(user_id, cycle.id)
    try:
        total = await redis.decrby(key, back)
        if total < 0:
            await redis.incrby(key, -total)
    except RedisError:
        logger.warning("Live talk refund failed; Redis unavailable user=%s", user_id)
