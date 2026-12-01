"""The daily dollar limits (owner, 2026-11-30; pre-launch review B1, B4, H9).

Every recorded cost adds to everyone's counter and to the bound spender's own. A user at
their ceiling (Free $0.50, Pro $5) is stopped and nobody else is; the global cap pauses
Free while Pro keeps working to its own hard cap; each cap's 50/80/100 % is alerted once
a day; a web search that reached Tavily is counted.
"""

from __future__ import annotations

import asyncio
import contextvars
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core import sentry as core_sentry
from app.core import spend_counter
from app.core.config import Settings
from app.core.jobs import queue as jobs_queue
from app.core.spend_counter import (
    Spender,
    bind_spender,
    current_spender,
    get_global_spend_micro_usd,
    record_global_spend,
    spending_for,
    user_spend_key,
)
from app.services import quota as quota_service
from app.services.quota import spend_alerts

_CAPPED = Settings(daily_global_spend_usd=10.0)


@pytest.fixture(autouse=True)
def _alerts_raised_by_no_process() -> Iterator[None]:
    """Each test starts as a new machine would: nothing raised in this process yet."""
    spend_alerts._raised.clear()
    yield
    spend_alerts._raised.clear()


def _fresh(coro: Any) -> Any:
    """Run *coro* in a context of its own: no spender, no turn, as a request starts."""
    return contextvars.Context().run(asyncio.ensure_future, coro)


async def _user_spend(redis: Any, user_id: str) -> float:
    return int(await redis.get(user_spend_key(user_id)) or 0) / 1_000_000


@pytest.mark.asyncio
async def test_a_recorded_cost_counts_for_everyone_and_for_its_spender(fake_redis) -> None:
    alice, bob = str(uuid4()), str(uuid4())

    async def spend() -> None:
        bind_spender(alice, "free")
        await record_global_spend(fake_redis, 0.25)
        # A caller that names the user (live talk's settle, its hang-up job) charges them.
        await record_global_spend(fake_redis, 0.10, user_id=bob)

    await _fresh(spend())
    # Outside any request: everyone's only.
    await _fresh(record_global_spend(fake_redis, 1.0))
    assert await get_global_spend_micro_usd(fake_redis) == 1_350_000
    assert await _user_spend(fake_redis, alice) == 0.25
    assert await _user_spend(fake_redis, bob) == 0.10


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("plan", "everyone_usd", "own_usd", "stop"),
    [
        # Under every limit.
        ("free", 1.0, 0.10, None),
        ("pro", 1.0, 1.00, None),
        # The global cap ($10) pauses Free; Pro keeps working to its hard cap (3x: $30).
        ("free", 10.0, 0.10, "plan_cap"),
        ("pro", 10.0, 1.00, None),
        ("pro", 29.99, 1.00, None),
        ("pro", 30.0, 1.00, "plan_cap"),
        # A user's own ceiling: Free $0.50, Pro $5.
        ("free", 1.0, 0.50, "user_ceiling"),
        ("pro", 1.0, 4.99, None),
        ("pro", 6.0, 5.00, "user_ceiling"),
    ],
)
async def test_which_limit_stops_a_spender(fake_redis, plan, everyone_usd, own_usd, stop) -> None:
    user = str(uuid4())
    await fake_redis.set(spend_counter.spend_key(), int(everyone_usd * 1_000_000))
    await fake_redis.set(user_spend_key(user), int(own_usd * 1_000_000))

    async def check() -> tuple[Any, bool, bool]:
        bind_spender(user, plan)
        found = await quota_service.spend_stop(fake_redis, _CAPPED)
        return (
            found,
            await quota_service.global_spend_exceeded(fake_redis, _CAPPED),
            (quota_service.user_spend_reached()),
        )

    found, exceeded, users_own = await _fresh(check())
    assert found == stop
    assert exceeded is (stop is not None)
    assert users_own is (stop == "user_ceiling")


@pytest.mark.asyncio
async def test_one_user_at_their_ceiling_stops_only_that_user(fake_redis) -> None:
    spent, other = str(uuid4()), str(uuid4())
    await fake_redis.set(user_spend_key(spent), 600_000)  # $0.60, past Free's $0.50

    async def stopped(user_id: str) -> bool:
        bind_spender(user_id, "free")
        return await quota_service.global_spend_exceeded(fake_redis, _CAPPED)

    assert await _fresh(stopped(spent)) is True
    assert await _fresh(stopped(other)) is False
    # No spender (the app's own work outside a request): only the global cap applies.
    assert await _fresh(quota_service.global_spend_exceeded(fake_redis, _CAPPED)) is False


@pytest.mark.asyncio
async def test_a_configured_pro_hard_cap_replaces_three_times_the_global(fake_redis) -> None:
    settings = Settings(daily_global_spend_usd=10.0, daily_global_spend_usd_pro=15.0)
    await fake_redis.set(spend_counter.spend_key(), 15_000_000)

    async def stop() -> Any:
        bind_spender(uuid4(), "pro")
        return await quota_service.spend_stop(fake_redis, settings)

    assert await _fresh(stop()) == "plan_cap"


@pytest.mark.asyncio
async def test_each_cap_level_is_alerted_once_a_day(fake_redis) -> None:
    """50/80/100 % of Free's cap ($10) and of Pro's ($30): a log line and a Sentry event,
    each level once, however many checks read it and on however many machines."""
    events: list[str] = []

    def sent(message: str, *, level: str) -> None:
        events.append(f"{level}:{message}")

    async def check_at(usd: float) -> None:
        await fake_redis.set(spend_counter.spend_key(), int(usd * 1_000_000))
        for _ in range(3):
            await quota_service.spend_stop(fake_redis, _CAPPED)

    with patch.object(core_sentry, "report_message", side_effect=sent):
        await _fresh(check_at(4.0))
        assert events == []
        await _fresh(check_at(5.0))
        await _fresh(check_at(8.5))
        await _fresh(check_at(10.0))
        await _fresh(check_at(15.0))
        # A second machine (its own memory) reads the same day: Redis says it was raised.
        spend_alerts._raised.clear()
        await _fresh(check_at(24.0))
    assert events == [
        "warning:Spend alert: free cap at 50%",
        "warning:Spend alert: free cap at 80%",
        "error:Spend alert: free cap at 100%",
        "warning:Spend alert: pro cap at 50%",
        "warning:Spend alert: pro cap at 80%",
    ]


@pytest.mark.asyncio
async def test_a_user_reaching_their_ceiling_is_alerted_once(fake_redis) -> None:
    user = str(uuid4())
    await fake_redis.set(user_spend_key(user), 5_000_000)
    events: list[str] = []

    async def check() -> None:
        bind_spender(user, "pro")
        for _ in range(3):
            await quota_service.spend_stop(fake_redis, _CAPPED)

    with patch.object(
        core_sentry, "report_message", side_effect=lambda m, *, level: events.append(m)
    ):
        await _fresh(check())
    # No user id reaches Sentry: the log line names it.
    assert events == ["Spend alert: a user reached their daily ceiling"]


def test_a_job_carries_and_restores_its_spender() -> None:
    """A job queued in a user's request spends as that user in the worker, and the next
    job, queued by no one, spends as no one."""
    user = str(uuid4())
    seen: list[Spender | None] = []

    async def handler(_settings: Settings, _payload: dict[str, Any]) -> None:
        seen.append(current_spender())

    async def run() -> None:
        with spending_for(Spender(user, "pro")):
            fields = jobs_queue.job_fields("spender_probe", {"user_id": user})
        assert fields["spender"] == f"{user}:pro"
        bare = jobs_queue.job_fields("spender_probe", {})
        assert "spender" not in bare
        jobs_queue.register("spender_probe", handler)
        await jobs_queue._dispatch(Settings(), fields)
        await jobs_queue._dispatch(Settings(), bare)
        assert current_spender() is None

    asyncio.run(run())
    assert seen == [Spender(user, "pro"), None]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tavily_key", "skip_tavily", "counted_usd"),
    [
        ("tvly-test", False, quota_service.TAVILY_SEARCH_SPEND_USD),
        # The turn's searches are used up or reserved nothing: DuckDuckGo, free.
        ("tvly-test", True, 0.0),
        # No Tavily key: no Tavily call.
        ("", False, 0.0),
    ],
)
async def test_a_search_that_reached_tavily_is_counted(
    fake_redis, tavily_key, skip_tavily, counted_usd
) -> None:
    from app.modules.web_search import search_cache

    user = str(uuid4())
    settings = Settings(tavily_api_key=tavily_key, web_search_enabled=True)
    budget = AsyncMock()
    budget.skip_tavily = AsyncMock(return_value=skip_tavily)
    budget.daily_limit_reached = False
    budget.note_provider_call = lambda: None
    budget.record_search = lambda *, failed: None

    async def search() -> None:
        bind_spender(user, "pro")
        await search_cache._search_with_cache(
            settings, "weather in Paris", max_results=3, budget=budget, redis=fake_redis
        )

    with patch.object(search_cache.web_search_gateway, "search_web", AsyncMock(return_value=[])):
        await _fresh(search())
    counted = await get_global_spend_micro_usd(fake_redis) / 1_000_000
    assert counted == pytest.approx(counted_usd)
    assert await _user_spend(fake_redis, user) == pytest.approx(counted_usd)
