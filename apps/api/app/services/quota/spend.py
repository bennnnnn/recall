"""UTC-day spend limits: what each call adds, and what the caps stop.

The counters are ``core/spend_counter.py``: everyone's, and each user's beside it. Every
model call, a chat turn's tool rounds and reply stream included, is priced by the gateway
that makes it at its own model's rate (``gateways/llm_spend.py``), whether or not a reply
saves. The prices below are for calls without a token count: images, photo lookup, web
search, scan reads, voice and live talk.

Two limits stop paid work (``spend_stop``), each the plan's (``billing.entitlements``):
everyone's spend reaching the plan's cap (Free's is ``DAILY_GLOBAL_SPEND_USD``, the guard
against a runaway bill; Pro's a higher hard cap, so a runaway day pauses Free while Pro
keeps working), and the user's own spend reaching their ceiling (Pro $5, Free $0.50),
which stops that user's paid work and nobody else's.

Live talk is outside both (owner, 2026-12-01): its only limit is the plan's minutes
(``live_talk``), so its estimate goes to a counter of its own that no limit reads
(``record_live_talk_spend``), kept for the spend numbers.
"""

import logging
import math
from contextvars import ContextVar
from datetime import date
from typing import Literal
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.redis_counters import incr_with_ttl
from app.core.spend_counter import (
    MICRO_USD_PER_USD,
    SPEND_KEY_TTL_SECONDS,
    current_spender,
    get_global_spend_micro_usd,
    record_global_spend,
    spend_key,
    spend_pause_reason,
    spend_this_turn,
    usd_to_micro_usd,
    user_spend_key,
)
from app.exceptions import RedisUnavailableError
from app.modules.billing.entitlements import daily_spend_ceiling_usd, spend_cap_usd
from app.services.quota.counters import refund_daily
from app.services.quota.spend_alerts import note_global_spend, note_user_ceiling

logger = logging.getLogger(__name__)

__all__ = [
    "IMAGE_GEN_SPEND_USD",
    "IMAGE_SEARCH_SPEND_USD",
    "LIVE_TALK_SPEND_USD_PER_MINUTE",
    "MATHPIX_READ_SPEND_USD",
    "STT_OPENAI_LARGE_SPEND_USD",
    "STT_OPENAI_SPEND_USD",
    "STT_WHISPER_SPEND_USD",
    "TAVILY_SEARCH_SPEND_USD",
    "SpendStop",
    "get_global_spend_micro_usd",
    "global_spend_exceeded",
    "live_talk_spend_key",
    "live_talk_spend_usd",
    "record_global_spend",
    "record_live_talk_spend",
    "record_tavily_spend",
    "record_voice_spend",
    "release_global_spend",
    "release_live_talk_spend",
    "spend_pause_reason",
    "spend_stop",
    "user_spend_reached",
]

IMAGE_GEN_SPEND_USD = 0.03
# Tavily image search + one SSRF-safe fetch (cheaper than image-gen, still billed).
IMAGE_SEARCH_SPEND_USD = 0.01
# One Tavily web search: a basic search is one API credit, $0.008 at Tavily's
# pay-as-you-go price (2026-11), the dearest it bills one. Counted whenever the search
# reached Tavily (``web_search.search_cache``); DuckDuckGo costs nothing.
TAVILY_SEARCH_SPEND_USD = 0.008
# One photo's Mathpix call. A vision read of the page is priced by the
# gateway on top, so this stays the old all-in estimate (conservative).
MATHPIX_READ_SPEND_USD = 0.005
# One recorded clip, by the transcriber that took it (``speech.service``; a Whisper failure
# then asked of OpenAI adds both). The phone stops a take at 45 s; the server takes up to
# 5 MB, about 310 s of the phone's 128 kbps AAC, and each estimate covers that whole upload.
# Whisper Large V3 Turbo on OpenRouter bills per second, $0.0000111/s at its dearest host
# (OpenRouter picks it): 310 s is $0.0035.
STT_WHISPER_SPEND_USD = 0.004
# gpt-4o-mini-transcribe bills tokens ($3/M audio in, $5/M text out): an 11 s Amharic clip
# named in the prompt read 128 tokens and once wrote 118 Ethiopic ones, about $0.001 (Hindi
# about half that), so 310 s is about $0.028.
STT_OPENAI_SPEND_USD = 0.03
# gpt-4o-transcribe (Amharic) bills twice mini's rates ($6/M audio in, $10/M text out): an
# 11 s Amharic clip read 112 audio tokens and wrote 129 Ethiopic ones, about $0.002
# (2026-11-24), so 310 s of speech is about $0.055.
STT_OPENAI_LARGE_SPEND_USD = 0.06
# Listen (TTS) is priced per clip by its characters, at its model's catalog rate
# (``ChatModel.usd_per_m_chars``): ``modules/speech/service.synthesize_speech``.
# An upper estimate of one minute of gpt-realtime conversation: audio both
# ways plus the context each reply re-reads. Live talk is priced by time, not
# by saved turn: the phone posts the turns, so a count of them is the client's.
LIVE_TALK_SPEND_USD_PER_MINUTE = 0.20


# Why paid work stops: everyone's spend at the plan's cap, or the user's at their ceiling.
SpendStop = Literal["plan_cap", "user_ceiling"]
# What the last check in this context found, for the refusal that follows it.
_last_stop: ContextVar[SpendStop | None] = ContextVar("last_spend_stop", default=None)


async def spend_stop(redis: Redis, settings: Settings) -> SpendStop | None:
    """Which spend limit stops the bound spender's paid work now, or None.

    Reads today's levels once per turn (``core.spend_counter.spend_this_turn``) and only
    when a limit applies: with no cap and no spender (dev, tests) nothing is read. Redis
    down raises ``RedisUnavailableError`` (fail closed): a request answers 503
    unavailable, the chat its ``unavailable`` frame, and work nobody waits on skips. It
    returned True once, so an outage said the day's cap was reached.
    """
    stop = await _stop_now(redis, settings)
    _last_stop.set(stop)
    return stop


async def _stop_now(redis: Redis, settings: Settings) -> SpendStop | None:
    spender = current_spender()
    plan = spender.plan if spender else None
    cap = spend_cap_usd(plan, settings)
    ceiling = daily_spend_ceiling_usd(plan, settings) if spender else 0.0
    if cap <= 0 and ceiling <= 0:
        return None
    try:
        levels = await spend_this_turn(redis)
    except RedisError as exc:
        logger.warning("Spend check failed; failing closed as unavailable", exc_info=True)
        raise RedisUnavailableError() from exc
    await note_global_spend(
        redis,
        levels.everyone,
        {"free": spend_cap_usd("free", settings), "pro": spend_cap_usd("pro", settings)},
    )
    if cap > 0 and levels.everyone >= usd_to_micro_usd(cap):
        return "plan_cap"
    if spender and ceiling > 0 and (levels.user or 0) >= usd_to_micro_usd(ceiling):
        await note_user_ceiling(redis, spender.user_id, levels.user or 0, ceiling)
        return "user_ceiling"
    return None


async def global_spend_exceeded(redis: Redis, settings: Settings) -> bool:
    """True when a spend limit stops the bound spender's paid work (``spend_stop``): the
    plan's share of today's spend, or the user's own ceiling. A plain yes or no for the
    checks that skip silently; a refusal the user reads asks ``user_spend_reached`` which
    one it was."""
    return await spend_stop(redis, settings) is not None


def user_spend_reached() -> bool:
    """After a spend check refused: True when it was the user's own ceiling, so the
    refusal says their day's limit is reached, not that Recall is paused. Answered from
    that check (``_last_stop``), with no second read."""
    return _last_stop.get() == "user_ceiling"


async def release_global_spend(
    redis: Redis, usd: float, *, day: date, user_id: UUID | str | None = None
) -> None:
    """Give back spend recorded on *day* that never happened, never below 0: everyone's,
    and *user_id*'s when it was charged to a user.

    Rounds down, so a release never exceeds what ``record_global_spend``
    rounded up.
    """
    amount = math.floor(round(usd * MICRO_USD_PER_USD, 6))
    if amount > 0:
        await refund_daily(redis, spend_key(day), amount=amount)
        if user_id is not None:
            await refund_daily(redis, user_spend_key(user_id, day), amount=amount)


def live_talk_spend_usd(seconds: int) -> float:
    return max(0, seconds) * LIVE_TALK_SPEND_USD_PER_MINUTE / 60


def live_talk_spend_key(day: date) -> str:
    """The day's live talk spend, everyone's: for the numbers, read by no limit."""
    return f"spend_live_musd:{day.isoformat()}"


async def record_live_talk_spend(redis: Redis, usd: float, *, day: date) -> None:
    """Add live talk's estimate to its own counter: never everyone's nor the user's, so a
    call adds to no cap or ceiling and nothing it costs stops chat, pictures or voice."""
    amount = usd_to_micro_usd(usd)
    if amount > 0:
        await incr_with_ttl(redis, live_talk_spend_key(day), amount, SPEND_KEY_TTL_SECONDS)


async def release_live_talk_spend(redis: Redis, usd: float, *, day: date) -> None:
    """Give back live talk spend recorded on *day* that never happened, never below 0."""
    amount = math.floor(round(usd * MICRO_USD_PER_USD, 6))
    if amount > 0:
        await refund_daily(redis, live_talk_spend_key(day), amount=amount)


async def record_tavily_spend(redis: Redis) -> None:
    """One web search that reached Tavily, for everyone's spend and the user's. Best
    effort: a search's answer is never lost to the meter (pre-launch review H9: Tavily
    counted against no cap)."""
    try:
        await record_global_spend(redis, TAVILY_SEARCH_SPEND_USD)
    except Exception:
        logger.warning("Tavily spend not recorded", exc_info=True)


async def record_voice_spend(redis: Redis, usd: float) -> None:
    """Best-effort: voice cost must not fail the user path if Redis is unhappy."""
    try:
        await record_global_spend(redis, usd)
    except Exception:
        logger.exception("record_voice_spend failed")
