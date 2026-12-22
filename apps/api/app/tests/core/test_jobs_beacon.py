"""The worker's beacon: what an outside monitor reads to page when the worker stops.

The worker's own check lived on the worker Machine, where Fly showed it and no monitor
outside read it, and the queue's backlog was reported by the worker alone: a worker that
crashed or hung paged no one. Each jobs loop now writes the time to Redis, and the API's
``/health/worker`` answers 503 when none wrote for three minutes or a job waited ten.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core import jobs
from app.core.config import Settings
from app.core.jobs import beacon, worker
from app.core.jobs.admin import BACKLOG_AGE_ALERT_S
from app.routers import health
from app.tests.fakes import redis_mock

_NOW = 1_800_000_000.0


async def _old_undelivered_job(redis: Any, waited_s: float) -> None:
    """A job enqueued ``waited_s`` before ``_NOW`` that no worker took."""
    await worker._ensure_group(redis)
    await redis.xadd(jobs.JOBS_STREAM, {"type": "topic"}, id=f"{int((_NOW - waited_s) * 1000)}-0")


async def test_the_jobs_loop_writes_the_beacon_before_it_reads(fake_redis: Any) -> None:
    with (
        patch.object(worker, "get_jobs_redis_client", return_value=fake_redis),
        patch.object(fake_redis, "xreadgroup", AsyncMock(side_effect=asyncio.CancelledError)),
        pytest.raises(asyncio.CancelledError),
    ):
        await worker._worker_loop(Settings())
    assert float(await fake_redis.get(beacon.BEACON_KEY)) > 0
    assert 0 < await fake_redis.ttl(beacon.BEACON_KEY) <= beacon.BEACON_STALE_S


@pytest.mark.parametrize(("interval", "writes"), [(3_600.0, 1), (0.0, 3)])
async def test_the_jobs_loop_writes_the_beacon_once_per_interval(
    fake_redis: Any, interval: float, writes: int
) -> None:
    """Three passes of the loop: one beacon inside an interval, one a pass past it."""
    reads = AsyncMock(side_effect=[[], [], asyncio.CancelledError()])
    with (
        patch.object(worker, "get_jobs_redis_client", return_value=fake_redis),
        patch.object(worker, "BEACON_INTERVAL_S", interval),
        patch.object(worker, "write_beacon", AsyncMock()) as write,
        patch.object(fake_redis, "xreadgroup", reads),
        pytest.raises(asyncio.CancelledError),
    ):
        await worker._worker_loop(Settings())
    assert write.await_count == writes


async def test_a_failed_beacon_write_never_reaches_the_loop() -> None:
    redis = redis_mock()
    redis.set.side_effect = ConnectionError("redis down")
    await beacon.write_beacon(redis, _NOW)


@pytest.mark.parametrize(
    ("beacon_value", "waited_s", "problem"),
    [
        (None, None, "worker_silent"),
        (str(_NOW - beacon.BEACON_STALE_S), None, "worker_silent"),
        ("not a time", None, "worker_silent"),
        (str(_NOW - 10), None, None),
        (str(_NOW - 10), BACKLOG_AGE_ALERT_S - 60, None),
        (str(_NOW - 10), BACKLOG_AGE_ALERT_S + 60, "jobs_waiting"),
    ],
)
async def test_jobs_problem_reads_the_beacon_then_the_oldest_waiting_job(
    fake_redis: Any, beacon_value: str | None, waited_s: float | None, problem: str | None
) -> None:
    if beacon_value is not None:
        await fake_redis.set(beacon.BEACON_KEY, beacon_value)
    if waited_s is not None:
        await _old_undelivered_job(fake_redis, waited_s)
    assert await beacon.jobs_problem(fake_redis, _NOW) == problem


async def test_a_quiet_scheduler_is_a_problem_while_the_jobs_loop_runs(fake_redis: Any) -> None:
    """#3149 review: a hung reminder cycle kept the process up and the jobs loop writing
    the beacon, so /health/worker said ok and no one was paged."""
    await fake_redis.set(beacon.BEACON_KEY, str(_NOW - 10))
    await beacon.write_stale_schedulers(fake_redis, ["push-reminders"], now=_NOW)
    assert await beacon.jobs_problem(fake_redis, _NOW) == "schedulers_stale"
    assert await fake_redis.ttl(beacon.STALE_WORKERS_KEY) == beacon.BEACON_STALE_S
    await beacon.write_stale_schedulers(fake_redis, [])
    assert await beacon.jobs_problem(fake_redis, _NOW) is None


async def test_another_worker_cannot_clear_an_outage(fake_redis: Any) -> None:
    await beacon.write_beacon(fake_redis, _NOW)
    await beacon.write_stale_schedulers(fake_redis, ["push"], worker_id="blue", now=_NOW)
    for stale in ([], ["billing"], []):
        await beacon.write_stale_schedulers(fake_redis, stale, worker_id="green", now=_NOW)
        assert await beacon.jobs_problem(fake_redis, _NOW) == "schedulers_stale"
    later = _NOW + beacon.BEACON_STALE_S
    await beacon.write_beacon(fake_redis, later)
    assert await beacon.jobs_problem(fake_redis, later) is None


async def test_a_refreshed_note_outlives_its_first_expiry(fake_redis: Any) -> None:
    """#3149 review: a scheduler hung for longer than one note's life stays an outage while
    its watchdog keeps reporting it (each report moves its expiry on)."""
    await beacon.write_stale_schedulers(fake_redis, ["push"], worker_id="blue", now=_NOW)
    refreshed = _NOW + beacon.BEACON_STALE_S - 10
    await beacon.write_stale_schedulers(fake_redis, ["push"], worker_id="blue", now=refreshed)
    past_first = _NOW + beacon.BEACON_STALE_S + 10
    await beacon.write_beacon(fake_redis, past_first)
    assert await beacon.jobs_problem(fake_redis, past_first) == "schedulers_stale"
    past_refresh = refreshed + beacon.BEACON_STALE_S
    await beacon.write_beacon(fake_redis, past_refresh)
    assert await beacon.jobs_problem(fake_redis, past_refresh) is None


def test_a_worker_is_named_by_its_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """A worker restarted on its Machine (a deploy) owns, and clears, what its last run noted."""
    monkeypatch.setenv("FLY_MACHINE_ID", "e286de4f711e86")
    assert beacon._machine_worker_id() == "e286de4f711e86"
    monkeypatch.delenv("FLY_MACHINE_ID")
    first, second = beacon._machine_worker_id(), beacon._machine_worker_id()
    assert len(first) == 32 and first != second


async def test_a_silent_worker_outranks_a_quiet_scheduler(fake_redis: Any) -> None:
    await beacon.write_stale_schedulers(fake_redis, ["push-reminders"], now=_NOW)
    assert await beacon.jobs_problem(fake_redis, _NOW) == "worker_silent"


@pytest.mark.parametrize("stale", [["push-reminders"], []], ids=["write", "clear"])
async def test_a_failed_scheduler_note_tells_the_watchdog_to_retry(stale: list[str]) -> None:
    redis = redis_mock()
    operation = redis.zadd if stale else redis.zrem
    operation.side_effect = ConnectionError("redis down")
    assert await beacon.write_stale_schedulers(redis, stale) is False
    operation.assert_awaited_once()


async def test_the_waiting_age_reads_one_entry_however_long_the_backlog(fake_redis: Any) -> None:
    """Counting the backlog may read every waiting entry (Redis without a lag field):
    the health probe needs only the oldest, or a long backlog would time it out."""
    await fake_redis.set(beacon.BEACON_KEY, str(_NOW - 10))
    await _old_undelivered_job(fake_redis, BACKLOG_AGE_ALERT_S + 60)
    for i in range(50):
        await fake_redis.xadd(jobs.JOBS_STREAM, {"type": "topic", "i": str(i)})
    real_xrange, real_groups = fake_redis.xrange, fake_redis.xinfo_groups

    async def groups_without_lag(*args: Any) -> list[dict[str, Any]]:
        return [{k: v for k, v in g.items() if k != "lag"} for g in await real_groups(*args)]

    with (
        patch.object(fake_redis, "xinfo_groups", side_effect=groups_without_lag),
        patch.object(fake_redis, "xrange", side_effect=real_xrange) as xrange,
    ):
        assert await beacon.jobs_problem(fake_redis, _NOW) == "jobs_waiting"
    assert [call.kwargs.get("count") for call in xrange.call_args_list] == [1]


async def test_a_job_a_worker_took_is_no_waiting_job(fake_redis: Any) -> None:
    await fake_redis.set(beacon.BEACON_KEY, str(_NOW - 10))
    await _old_undelivered_job(fake_redis, BACKLOG_AGE_ALERT_S + 60)
    await fake_redis.xreadgroup(jobs.JOBS_GROUP, "w", {jobs.JOBS_STREAM: ">"}, count=10)
    assert await beacon.jobs_problem(fake_redis, _NOW) is None


# ── /health/worker ─────────────────────────────────────────────────────────


@pytest.fixture
def fresh_worker_check() -> Iterator[None]:
    check = health.DependencyCheck(
        health.worker_problem, ttl_seconds=health.WORKER_CHECK_TTL_SECONDS
    )
    with patch.object(health, "WORKER_CHECK", check):
        yield


async def _get_worker_health() -> Any:
    from app.main import create_app

    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get("/health/worker")


@pytest.mark.usefixtures("fresh_worker_check")
async def test_health_worker_answers_ok_while_a_jobs_loop_writes(fake_redis: Any) -> None:
    await beacon.write_beacon(fake_redis)
    response = await _get_worker_health()
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.usefixtures("fresh_worker_check")
async def test_health_worker_pages_when_no_jobs_loop_wrote(fake_redis: Any) -> None:
    response = await _get_worker_health()
    assert response.status_code == 503
    assert response.json() == {"status": "down", "problem": "worker_silent"}


@pytest.mark.usefixtures("fresh_worker_check")
async def test_health_worker_pages_when_redis_does_not_answer() -> None:
    redis = redis_mock()
    redis.get.side_effect = ConnectionError("redis.internal:6379 refused")
    with patch.object(health, "get_redis_client", return_value=redis):
        response = await _get_worker_health()
    assert response.status_code == 503
    assert response.json() == {"status": "down", "problem": "redis_unreachable"}
    assert "redis.internal" not in response.text


@pytest.mark.usefixtures("fresh_worker_check")
async def test_worker_probe_cancels_a_hung_read() -> None:
    cancelled = asyncio.Event()

    async def stalled(*_args: object) -> None:
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    redis = redis_mock()
    redis.get.side_effect = stalled
    with (
        patch.object(health, "get_redis_client", return_value=redis),
        patch.object(health, "WORKER_CHECK_TIMEOUT_SECONDS", 0.02),
    ):
        response = await asyncio.wait_for(_get_worker_health(), timeout=1)
    assert cancelled.is_set()
    assert response.status_code == 503
    assert response.json() == {"status": "down", "problem": "redis_unreachable"}


@pytest.mark.usefixtures("fresh_worker_check")
async def test_health_worker_reads_redis_once_per_window(fake_redis: Any) -> None:
    await beacon.write_beacon(fake_redis)
    with patch.object(health, "jobs_problem", AsyncMock(return_value=None)) as read:
        for _ in range(5):
            assert (await _get_worker_health()).status_code == 200
    assert read.await_count == 1
