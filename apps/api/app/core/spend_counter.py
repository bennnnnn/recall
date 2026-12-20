"""The UTC-day spend counters: estimated provider dollars, in Redis, for everyone and per user.

Infrastructure, so the gateways can add what each model call cost; what the caps stop
(the plan's share of the global counter, each user's own ceiling) and the fixed prices
live in ``services/quota/spend.py``.

Integer micro-dollars (1e-6 USD) so INCRBY stays atomic, rounded UP so no
paid call ever records as free. The previous unit was 1e-3 USD with
round(): a typical $0.0002-0.0005 free-chat turn recorded 0, and the cap
never saw free-tier traffic.

Who a cost is for is the *spender* bound in the context: the signed-in user of an HTTP
request (``core/deps.get_current_user``), the chat turn's user, or the user a background
job was queued for (``core/jobs`` carries it on the entry). Every recorded cost adds to the
global counter and, when a spender is bound (or a caller names the user), to that user's
counter too, in one transaction. Tasks started inside a request or a turn inherit it, so a
model call metered on its own task (``gateways/llm_spend``) is charged to the same user.
"""

import asyncio
import math
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID

from redis.asyncio import Redis

from app.core.config import Settings
from app.core.readings import keep_for_turn, kept_for_turn
from app.core.redis_counters import incr_with_ttl
from app.core.turn_spend import add_to_turn_spend, nano_usd
from app.exceptions import RedisUnavailableError

MICRO_USD_PER_USD = 1_000_000
# A day's counter outlives it long enough to read yesterday, then expires.
SPEND_KEY_TTL_SECONDS = 60 * 60 * 48
# One user's counter: ``<prefix>:<user id>:<UTC day>``, the shape of every per-user daily
# counter, so account delete carries it to a new account like the others
# (``services/quota/carryover``).
USER_SPEND_PREFIX = "spendu"


@dataclass(frozen=True, slots=True)
class Spender:
    """Who the work in this context spends for: a user id and their plan id as stored
    (``modules/billing/entitlements.plan_of`` reads it; anything unknown is free)."""

    user_id: str
    plan: str


_spender: ContextVar[Spender | None] = ContextVar("spender", default=None)


def bind_spender(user_id: UUID | str, plan: str | None) -> None:
    """Charge what this request or turn spends to *user_id* (tasks it starts inherit it).

    Set for the rest of the current task: a request's and a turn's task end with them,
    so nothing carries to another user's work. A worker running jobs one after another
    uses ``spending_for`` instead, which resets."""
    _spender.set(Spender(str(user_id), plan or "free"))


@contextmanager
def spending_for(spender: Spender | None) -> Iterator[None]:
    """Charge what the block spends to *spender* (None: to no user), then restore."""
    token = _spender.set(spender)
    try:
        yield
    finally:
        _spender.reset(token)


def current_spender() -> Spender | None:
    return _spender.get()


def spend_key(day: date | None = None) -> str:
    return f"spend_musd:{(day or datetime.now(UTC).date()).isoformat()}"


def user_spend_key(user_id: UUID | str, day: date | None = None) -> str:
    return f"{USER_SPEND_PREFIX}:{user_id}:{(day or datetime.now(UTC).date()).isoformat()}"


def usd_to_micro_usd(usd: float) -> int:
    if usd <= 0:
        return 0
    # round() first strips float noise (0.0004 * 1e6 = 400.00000000000006).
    return max(1, math.ceil(round(usd * MICRO_USD_PER_USD, 6)))


async def record_global_spend(
    redis: Redis,
    usd: float,
    *,
    day: date | None = None,
    user_id: UUID | str | None = None,
    in_turn: bool = True,
) -> int:
    """Add estimated dollars to today's spend (or *day*'s): the global counter, and the
    counter of *user_id* or else of the bound spender, in one transaction.

    Spent while a chat turn runs (a web search, a photo lookup), it is also the turn's
    (``core/turn_spend``), before the write, so a turn that settles while the write is in
    flight still holds it; work started ``outside_turn`` (an answer photo, a picture beside
    the reply) is not, and voice passes ``in_turn=False``. ``in_turn=False`` for a caller
    that added it itself: ``gateways/llm_spend._meter`` (a model call, a scan's Mathpix OCR
    through ``meter_reported_cost``) adds it as the call ends and records it on its own
    task, so passing it in again would count it twice.

    Returns that day's global total in micro-USD.
    """
    amount = usd_to_micro_usd(usd)
    if amount <= 0:
        return await get_global_spend_micro_usd(redis)
    if in_turn:
        add_to_turn_spend(nano_usd(usd))
    spender = current_spender()
    owner = str(user_id) if user_id is not None else (spender.user_id if spender else None)
    if owner is None:
        return await incr_with_ttl(redis, spend_key(day), amount, SPEND_KEY_TTL_SECONDS)
    async with redis.pipeline(transaction=True) as pipe:
        pipe.incrby(spend_key(day), amount)
        pipe.expire(spend_key(day), SPEND_KEY_TTL_SECONDS, nx=True)
        pipe.incrby(user_spend_key(owner, day), amount)
        pipe.expire(user_spend_key(owner, day), SPEND_KEY_TTL_SECONDS, nx=True)
        total, _, _, _ = await pipe.execute()
    return int(total)


async def get_global_spend_micro_usd(redis: Redis) -> int:
    """Today's spend in micro-USD, everyone's.

    The pre-fix ``spend_mcents`` key lost its writer on 2026-10-15; its read missed
    every time after that and cost every model-calling path a command."""
    return int(await redis.get(spend_key()) or 0)


@dataclass(frozen=True, slots=True)
class SpendLevels:
    """Today's spend in micro-USD: everyone's, and the bound spender's (None: no spender)."""

    everyone: int
    user: int | None


async def _read_levels(redis: Redis, spender: Spender | None) -> SpendLevels:
    if spender is None:
        return SpendLevels(everyone=await get_global_spend_micro_usd(redis), user=None)
    everyone, user = await redis.mget([spend_key(), user_spend_key(spender.user_id)])
    return SpendLevels(everyone=int(everyone or 0), user=int(user or 0))


# The turn's one read of today's spend (``core.readings.keep_for_turn``).
_TURN_SPEND_READ = "global_spend_read"
# How long a turn's checks share one read: the reads a turn starts together (its admission,
# live read, figure, chart and formal reads) share it; a later check (the tool loop after
# the prompt is built, the follow-ups and jobs after the reply) reads again, so a cap
# crossed mid-turn, or Redis failing, stops the turn's extras as docs/PRODUCTION.md says
# (review of #2592).
TURN_SPEND_SHARED_SECONDS = 1.0


def _monotonic() -> float:
    return time.monotonic()


async def spend_this_turn(redis: Redis) -> SpendLevels:
    """Today's spend, one read for the checks a chat turn makes together: its admission and
    the reads it starts beside the reply each read the same keys, about six GETs a turn
    (audit, 2026-11-25). A check more than ``TURN_SPEND_SHARED_SECONDS`` after the turn's
    read reads again; outside a turn (a job, an HTTP request) each check reads it. Raises
    the RedisError of a read that failed: the caller decides what an outage means."""
    spender = current_spender()
    kept = kept_for_turn(_TURN_SPEND_READ)
    now = _monotonic()
    if kept is None or kept[1] != spender or now - kept[0] > TURN_SPEND_SHARED_SECONDS:
        kept = (now, spender, asyncio.ensure_future(_read_levels(redis, spender)))
        keep_for_turn(_TURN_SPEND_READ, kept)
    # Shielded: a caller that is stopped never cancels the read the others wait on.
    levels: SpendLevels = await asyncio.shield(kept[2])
    return levels


SpendCheck = Callable[[Redis, Settings], Awaitable[bool]]


async def spend_pause_reason(check: SpendCheck, redis: Redis, settings: Settings) -> str | None:
    """Why work nobody waits on (a background job, a turn's tools) skips now: a spend cap
    reached (the plan's share of today's global spend, or the user's own ceiling), or the
    spend unreadable (Redis down), where it fails closed; None when it may run. ``check``
    is ``services.quota.global_spend_exceeded`` as the caller reaches it. The one rule
    three callers each wrote (audit, 2026-11-25)."""
    try:
        return "global spend cap" if await check(redis, settings) else None
    except RedisUnavailableError:
        return "global spend unreadable (Redis down)"
