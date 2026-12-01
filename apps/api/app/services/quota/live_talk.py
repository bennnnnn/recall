"""Live talk minutes: an allowance per billing month, used through short leases.

The allowance counts per *cycle*: a billing month that starts on the day the account's
paid period started (``users.plan_period_started_at``, from RevenueCat; every month of a
yearly plan too), a free trial as one cycle of its own with its trial minutes, or the UTC
calendar month for an account the store named no period for (owner, 2026-11-30; it was
the calendar month for everyone, so a plan bought on the 30th had two allowances in two
days).

Live talk runs phone <-> OpenAI over WebRTC once the server mints a session, so the
server meters time at its own boundary, in leases: the mint reserves one short lease
(``live_talk_lease_seconds``) out of the cycle's seconds, and while the call runs the phone
renews it (``extend_live_talk_lease``), each renewal topping it back up to one lease from
now, never past the session's cap or the cycle's allowance. The server hangs the OpenAI
call up when the lease runs out unrenewed (``modules/speech/live_call.py``), so a phone
that never reports its end costs at most one lease; it reserved the whole 15-minute
session up front. The end settles to the time that actually passed (never refunding past
what was reserved), but only once the server has hung the OpenAI call up.

Its spend estimate follows the reservations (``LIVE_TALK_SPEND_USD_PER_MINUTE``) into a
counter of its own (``spend.record_live_talk_spend``): live talk counts toward no daily cap
or user ceiling, its only limit being these minutes (owner, 2026-12-01). A session may
save one turn per ``LIVE_TALK_SECONDS_PER_SAVE`` reserved seconds: the phone posts the
turns, so neither cost nor rows follow its count.
OpenAI reports a realtime call's token usage only on the call's own event channel (each
``response.done``), which the phone holds and the server does not, so the cost stays this
per-minute estimate (docs/PRODUCTION.md).
"""

import calendar
import logging
import math
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.redis_counters import incr_with_ttl
from app.exceptions import RedisUnavailableError
from app.models.orm import User
from app.modules.billing.entitlements import is_paid, live_talk_minutes
from app.services.quota.counters import refund_daily
from app.services.quota.spend import (
    live_talk_spend_usd,
    record_live_talk_spend,
    release_live_talk_spend,
)

logger = logging.getLogger(__name__)

# A cycle's counter outlives a month long enough for a late settle, then expires.
MONTHLY_TTL = 60 * 60 * 24 * 40
# A reservation waits this long past its lease for the phone's end report.
_LIVE_TALK_SETTLE_GRACE_SECONDS = 15 * 60
# A spoken exchange (the user, then the reply) takes longer than this, so a
# real call never runs out of saves; a script posting fake turns does.
LIVE_TALK_SECONDS_PER_SAVE = 5
_LIVE_TALK_MIN_SAVES = 12
# Saves per user per minute, across every session they hold.
LIVE_TALK_SAVES_PER_MINUTE = 20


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


def _live_talk_reservation_key(user_id: UUID, session_id: str) -> str:
    return f"livetalk_res:{user_id}:{session_id}"


def _live_talk_saves_key(user_id: UUID, session_id: str) -> str:
    return f"livetalk_saves:{user_id}:{session_id}"


def live_talk_save_budget(reserved_seconds: int) -> int:
    """Turns one session may save: proportional to its reserved time."""
    return max(_LIVE_TALK_MIN_SAVES, math.ceil(reserved_seconds / LIVE_TALK_SECONDS_PER_SAVE))


async def live_talk_used_seconds(redis: Redis, user_id: UUID, *, cycle: str | None = None) -> int:
    """Seconds used of *cycle* (default: this UTC month, an account with no paid period)."""
    value = await redis.get(live_talk_cycle_key(user_id, cycle or utc_month()))
    return max(0, int(value or 0))


async def reserve_live_talk_seconds(
    redis: Redis,
    user_id: UUID,
    *,
    allowance_seconds: int,
    max_session_seconds: int,
    min_session_seconds: int,
    cycle: str | None = None,
) -> int:
    """Take up to *max_session_seconds* from the cycle's allowance. 0 = refused.

    INCRBY-then-trim keeps parallel mints honest: whoever lands past the
    allowance gives the excess back, and drops out entirely when what is left
    for it is under the minimum.
    """
    if allowance_seconds <= 0 or max_session_seconds <= 0:
        return 0
    floor = max(1, min_session_seconds)
    key = live_talk_cycle_key(user_id, cycle or utc_month())
    try:
        used = int(await redis.get(key) or 0)
        grant = min(max_session_seconds, allowance_seconds - used)
        if grant < floor:
            return 0
        total = await incr_with_ttl(redis, key, grant, MONTHLY_TTL)
        overshoot = total - allowance_seconds
        if overshoot > 0:
            if grant - overshoot < floor:
                await redis.incrby(key, -grant)
                return 0
            await redis.incrby(key, -overshoot)
            grant -= overshoot
        return grant
    except RedisError as exc:
        logger.warning(
            "Live talk reserve failed; Redis unavailable user=%s", user_id, exc_info=True
        )
        raise RedisUnavailableError() from exc


def _utc_day(timestamp_ms: int) -> date:
    return datetime.fromtimestamp(timestamp_ms / 1000, UTC).date()


def now_ms() -> int:
    """The clock leases and settles read (tests set it)."""
    return int(datetime.now(UTC).timestamp() * 1000)


@dataclass(frozen=True, slots=True)
class _Reservation:
    reserved: int
    started_ms: int
    cycle: str

    def seconds_left(self, at_ms: int) -> int:
        return max(0, self.reserved - (at_ms - self.started_ms) // 1000)

    def encoded(self) -> str:
        return f"{self.reserved}:{self.started_ms}:{self.cycle}"


def _decoded(raw: object) -> _Reservation | None:
    if raw is None:
        return None
    text = raw.decode() if isinstance(raw, bytes | bytearray) else str(raw)
    try:
        reserved_text, started_text, cycle = text.split(":", 2)
        return _Reservation(int(reserved_text), int(started_text), cycle)
    except ValueError:
        return None


async def record_live_talk_reservation(
    redis: Redis,
    user_id: UUID,
    session_id: str,
    *,
    reserved_seconds: int,
    cycle: str | None = None,
) -> None:
    """Remember a minted session: its first lease, its saves, and its spend."""
    started_ms = now_ms()
    ttl = reserved_seconds + _LIVE_TALK_SETTLE_GRACE_SECONDS
    reservation = _Reservation(reserved_seconds, started_ms, cycle or utc_month())
    async with redis.pipeline(transaction=True) as pipe:
        pipe.set(_live_talk_reservation_key(user_id, session_id), reservation.encoded(), ex=ttl)
        pipe.set(
            _live_talk_saves_key(user_id, session_id),
            live_talk_save_budget(reserved_seconds),
            ex=ttl,
        )
        await pipe.execute()
    await _record_spend(redis, user_id, reserved_seconds, started_ms)


async def _record_spend(redis: Redis, user_id: UUID, seconds: int, started_ms: int) -> None:
    try:
        spend = live_talk_spend_usd(seconds)
        await record_live_talk_spend(redis, spend, day=_utc_day(started_ms))
    except Exception:
        logger.exception("Live talk spend not recorded user=%s", user_id)


async def extend_live_talk_lease(
    redis: Redis,
    user_id: UUID,
    session_id: str,
    *,
    lease_seconds: int,
    max_session_seconds: int,
    allowance_seconds: int,
) -> int | None:
    """Renew a running session's lease: top it back up to *lease_seconds* from now, never
    past the session's cap or the cycle's allowance. Returns the seconds now left (the
    old lease's when nothing more could be granted), 0 once the lease ran out unrenewed,
    and None for a session that is not running (settled, never minted, past its grace).

    Two renewals at once can each reserve: the cycle may be charged a lease the record
    does not hold, which the end then keeps (never the other way round).
    """
    session_id = (session_id or "").strip()
    key = _live_talk_reservation_key(user_id, session_id)
    reservation = _decoded(await redis.get(key))
    if reservation is None:
        return None
    left = reservation.seconds_left(now_ms())
    if left <= 0:
        return 0
    wanted = min(lease_seconds - left, max_session_seconds - reservation.reserved)
    if wanted <= 0:
        return left
    grant = await reserve_live_talk_seconds(
        redis,
        user_id,
        allowance_seconds=allowance_seconds,
        max_session_seconds=wanted,
        min_session_seconds=1,
        cycle=reservation.cycle,
    )
    if grant <= 0:
        return left
    renewed = _Reservation(reservation.reserved + grant, reservation.started_ms, reservation.cycle)
    ttl = left + grant + _LIVE_TALK_SETTLE_GRACE_SECONDS
    added_saves = live_talk_save_budget(renewed.reserved) - live_talk_save_budget(
        reservation.reserved
    )
    async with redis.pipeline(transaction=True) as pipe:
        pipe.set(key, renewed.encoded(), ex=ttl)
        pipe.incrby(_live_talk_saves_key(user_id, session_id), added_saves)
        pipe.expire(_live_talk_saves_key(user_id, session_id), ttl)
        await pipe.execute()
    await _record_spend(redis, user_id, grant, reservation.started_ms)
    return left + grant


async def take_live_talk_save(redis: Redis, user_id: UUID, session_id: str) -> bool:
    """Spend one of this session's saves. False when none is left or it has none."""
    key = _live_talk_saves_key(user_id, (session_id or "").strip())
    async with redis.pipeline(transaction=True) as pipe:
        pipe.exists(key)
        pipe.decr(key)
        existed, left = await pipe.execute()
    if not existed:
        # DECR made a key with no TTL; a session minted before saves has none.
        await redis.delete(key)
        return False
    return int(left) >= 0


async def release_live_talk_seconds(
    redis: Redis, user_id: UUID, *, seconds: int, cycle: str | None = None
) -> None:
    """Give back seconds that were reserved but never became a session."""
    if seconds <= 0:
        return
    await refund_daily(redis, live_talk_cycle_key(user_id, cycle or utc_month()), amount=seconds)


async def live_talk_seconds_left(redis: Redis, user_id: UUID, session_id: str) -> int | None:
    """Seconds until this session's lease runs out (0 once it has); None when there is
    none to run out: settled, never minted, or past its grace."""
    reservation = _decoded(
        await redis.get(_live_talk_reservation_key(user_id, (session_id or "").strip()))
    )
    return None if reservation is None else reservation.seconds_left(now_ms())


async def settle_live_talk_session(redis: Redis, user_id: UUID, session_id: str) -> int | None:
    """Charge the time that passed since mint; refund the rest of the reservation.

    Returns the seconds charged, or None when there is nothing to settle (an
    unknown session, a second report, or one that came after the grace window,
    which keeps the full reservation). The server's clock decides: a phone
    cannot shorten its own session by reporting less.
    """
    reservation = _decoded(
        await redis.getdel(_live_talk_reservation_key(user_id, (session_id or "").strip()))
    )
    if reservation is None:
        return None
    elapsed = math.ceil(max(0, now_ms() - reservation.started_ms) / 1000)
    charged = min(reservation.reserved, elapsed)
    unused = reservation.reserved - charged
    await release_live_talk_seconds(redis, user_id, seconds=unused, cycle=reservation.cycle)
    try:
        await release_live_talk_spend(
            redis, live_talk_spend_usd(unused), day=_utc_day(reservation.started_ms)
        )
    except Exception:
        logger.exception("Live talk spend not released user=%s", user_id)
    return charged
