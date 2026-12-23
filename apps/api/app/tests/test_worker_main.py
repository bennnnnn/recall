"""Tests for the standalone worker entrypoint."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import Settings
from app.worker_main import EXIT_LOOP_DIED, _run_worker, dead_loops, wait_for_stop_or_death


@pytest.mark.asyncio
async def test_run_worker_uses_shared_bootstrap():
    settings = Settings(
        mock_llm_enabled=True,
        environment="development",
        worker_health_port=0,
    )
    initialize = AsyncMock()
    start = AsyncMock()
    shutdown = AsyncMock()
    with (
        patch("app.worker_main.get_settings", return_value=settings),
        patch("app.worker_main.process_bootstrap.initialize_process", initialize),
        patch("app.worker_main.process_bootstrap.start_worker_runtime", start),
        patch("app.worker_main.process_bootstrap.shutdown_process", shutdown),
        patch("app.worker_main.wait_for_stop_or_death", AsyncMock(return_value=[])),
    ):
        await _run_worker()

    initialize.assert_awaited_once_with(settings)
    start.assert_awaited_once_with(settings)
    shutdown.assert_awaited_once_with(
        stop_worker=True,
        drain_before_stop=False,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("dead", [[], ["push-reminders"]], ids=["clean stop", "loop died"])
async def test_a_stopping_worker_clears_its_scheduler_note(dead):
    """Review of #3149: a deploy starts new Machines (bluegreen), so the old worker's note of
    a hung scheduler outlived it and /health/worker answered 503 for a healthy release."""
    from app.core.jobs import beacon
    from app.core.redis import get_jobs_redis_client

    redis = get_jobs_redis_client()
    await beacon.write_stale_schedulers(redis, ["push-reminders"])
    order: list[str] = []
    real_note = beacon.write_stale_schedulers

    async def note(r, stale):
        order.append("note")
        return await real_note(r, stale)

    async def shutdown(**_kwargs):
        order.append("shutdown")

    with (
        patch("app.worker_main.get_settings", return_value=Settings(worker_health_port=0)),
        patch("app.worker_main.process_bootstrap.initialize_process", AsyncMock()),
        patch("app.worker_main.process_bootstrap.start_worker_runtime", AsyncMock()),
        patch("app.worker_main.process_bootstrap.shutdown_process", side_effect=shutdown),
        patch("app.worker_main.wait_for_stop_or_death", AsyncMock(return_value=dead)),
        patch("app.worker_main.write_stale_schedulers", side_effect=note),
    ):
        await _run_worker()

    assert await redis.zcard(beacon.STALE_WORKERS_KEY) == 0
    # While Redis is still open: before the process's shutdown closes it.
    assert order == ["note", "shutdown"]


@pytest.mark.asyncio
async def test_a_stop_does_not_wait_long_on_redis_for_the_note():
    async def hung(_r, _stale):
        await asyncio.Event().wait()

    with (
        patch("app.worker_main.get_settings", return_value=Settings(worker_health_port=0)),
        patch("app.worker_main.process_bootstrap.initialize_process", AsyncMock()),
        patch("app.worker_main.process_bootstrap.start_worker_runtime", AsyncMock()),
        patch("app.worker_main.process_bootstrap.shutdown_process", AsyncMock()) as shutdown,
        patch("app.worker_main.wait_for_stop_or_death", AsyncMock(return_value=[])),
        patch("app.worker_main.write_stale_schedulers", side_effect=hung),
        patch("app.worker_main.NOTE_CLEAR_TIMEOUT_SECONDS", 0.01),
    ):
        assert await asyncio.wait_for(_run_worker(), timeout=2) == 0
    shutdown.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_worker_starts_health_server_when_port_set():
    settings = Settings(
        mock_llm_enabled=True,
        environment="development",
        worker_health_port=8001,
    )
    fake_server = MagicMock()
    fake_server.serve = AsyncMock()
    fake_server.shutdown = AsyncMock()
    fake_config = MagicMock()
    with (
        patch("app.worker_main.get_settings", return_value=settings),
        patch("app.worker_main.process_bootstrap.initialize_process", AsyncMock()),
        patch("app.worker_main.process_bootstrap.start_worker_runtime", AsyncMock()),
        patch("app.worker_main.process_bootstrap.shutdown_process", AsyncMock()),
        patch("app.worker_main.wait_for_stop_or_death", AsyncMock(return_value=[])),
        patch("uvicorn.Server", return_value=fake_server) as server_ctor,
        patch("uvicorn.Config", return_value=fake_config) as config_ctor,
    ):
        await _run_worker()

    assert config_ctor.call_args.kwargs["port"] == 8001
    server_ctor.assert_called_once_with(fake_config)
    fake_server.shutdown.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_worker_shuts_down_on_sigterm():
    """SIGTERM used to end the worker without running its shutdown."""
    import asyncio
    import os
    import signal

    settings = Settings(
        mock_llm_enabled=True,
        environment="development",
        worker_health_port=0,
    )
    received: list[int] = []
    previous = signal.signal(signal.SIGTERM, lambda sig, _frame: received.append(sig))

    async def started(_settings):
        asyncio.get_running_loop().call_later(0.05, os.kill, os.getpid(), signal.SIGTERM)

    shutdown = AsyncMock()
    try:
        with (
            patch("app.worker_main.get_settings", return_value=settings),
            patch("app.worker_main.process_bootstrap.initialize_process", AsyncMock()),
            patch("app.worker_main.process_bootstrap.start_worker_runtime", started),
            patch("app.worker_main.process_bootstrap.shutdown_process", shutdown),
        ):
            await asyncio.wait_for(_run_worker(), timeout=5)
    finally:
        signal.signal(signal.SIGTERM, previous)

    assert received == []  # the worker handled it, not the stand-in handler
    shutdown.assert_awaited_once_with(stop_worker=True, drain_before_stop=False)


@pytest.mark.parametrize("status", [0, 1])
def test_worker_main_exits_with_the_run_status(status):
    with patch("app.worker_main._run_worker", AsyncMock(return_value=status)) as run_worker:
        from app.worker_main import main

        with pytest.raises(SystemExit) as exited:
            main()
    assert exited.value.code == status
    run_worker.assert_awaited_once()


@pytest.mark.parametrize(
    "jobs_alive, stopped, expected",
    [
        (True, [], []),
        (False, [], ["jobs"]),
        (True, ["push"], ["push"]),
        (False, ["engagement_nudges"], ["jobs", "engagement_nudges"]),
    ],
)
def test_dead_loops_names_the_jobs_consumer_and_ended_schedulers(jobs_alive, stopped, expected):
    with (
        patch("app.worker_main.jobs.is_worker_alive", return_value=jobs_alive),
        patch("app.worker_main.periodic.stopped_periodic", return_value=stopped),
    ):
        assert dead_loops() == expected


@pytest.mark.asyncio
async def test_run_worker_exits_nonzero_when_a_loop_dies():
    """Redis down at boot (or any crash) ended the jobs loop while the process
    idled on: Fly restarts a Machine only when its process exits, so jobs
    stopped until someone restarted the worker by hand."""
    settings = Settings(mock_llm_enabled=True, environment="development", worker_health_port=0)
    shutdown = AsyncMock()
    with (
        patch("app.worker_main.get_settings", return_value=settings),
        patch("app.worker_main.process_bootstrap.initialize_process", AsyncMock()),
        patch("app.worker_main.process_bootstrap.start_worker_runtime", AsyncMock()),
        patch("app.worker_main.process_bootstrap.shutdown_process", shutdown),
        patch("app.worker_main.WATCHDOG_INTERVAL_SECONDS", 0.01),
        patch("app.worker_main.dead_loops", side_effect=[[], ["jobs"]]),
    ):
        status = await asyncio.wait_for(_run_worker(), timeout=5)

    assert status == EXIT_LOOP_DIED
    shutdown.assert_awaited_once_with(stop_worker=True, drain_before_stop=False)


@pytest.mark.asyncio
async def test_wait_for_stop_or_death_returns_nothing_on_a_clean_stop():
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.02, stop.set)
    with patch("app.worker_main.dead_loops", return_value=[]):
        assert await wait_for_stop_or_death(stop, 0.005) == []


@pytest.mark.asyncio
async def test_the_watchdog_notes_a_quiet_scheduler_and_clears_it():
    """#3149 review: a scheduler that hung without ending kept the worker up and paged no
    one. The watchdog notes it for /health/worker, and clears the note once it recovers
    (and on its first look for its own prior note)."""
    from app.core.jobs import beacon
    from app.core.redis import get_jobs_redis_client

    redis = get_jobs_redis_client()
    await beacon.write_stale_schedulers(redis, ["startup"])
    stop = asyncio.Event()
    looks = iter([[], ["push-reminders"], ["push-reminders"], [], []])
    seen: list[int] = []

    def quiet() -> list[str]:
        try:
            return next(looks)
        except StopIteration:
            stop.set()
            return []

    async def note(r, stale):
        landed = await beacon.write_stale_schedulers(r, stale)
        seen.append(await redis.zcard(beacon.STALE_WORKERS_KEY))
        return landed

    with (
        patch("app.worker_main.dead_loops", return_value=[]),
        patch("app.worker_main.periodic.started_periodic_unhealthy", side_effect=quiet),
        patch("app.worker_main.write_stale_schedulers", side_effect=note),
    ):
        assert await asyncio.wait_for(wait_for_stop_or_death(stop, 0.001), timeout=5) == []

    # Cleared on the first look, noted (and refreshed) while quiet, cleared once on recovery.
    assert seen == [0, 1, 1, 0]


async def test_a_clear_redis_lost_is_tried_again_on_the_next_look():
    """Review of #3149: a scheduler recovered and the clear hit a Redis blip; the watchdog
    took it as cleared, so the old note answered 503 for a healthy worker until it expired."""
    stop = asyncio.Event()
    looks = iter([["push-reminders"], [], [], []])
    landed = iter([True, False, True])
    wrote: list[list[str]] = []

    def quiet() -> list[str]:
        try:
            return next(looks)
        except StopIteration:
            stop.set()
            return []

    async def note(_r, stale):
        wrote.append(list(stale))
        return next(landed)

    with (
        patch("app.worker_main.dead_loops", return_value=[]),
        patch("app.worker_main.periodic.started_periodic_unhealthy", side_effect=quiet),
        patch("app.worker_main.write_stale_schedulers", side_effect=note),
    ):
        assert await asyncio.wait_for(wait_for_stop_or_death(stop, 0.001), timeout=5) == []

    # Noted, the clear lost, the clear again, then nothing more to write.
    assert wrote == [["push-reminders"], [], []]


@pytest.mark.asyncio
async def test_a_hung_note_is_cancelled_before_the_next_watchdog_check():
    cancelled = asyncio.Event()

    async def stalled(*args):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    with (
        patch("app.worker_main.dead_loops", side_effect=[[], ["jobs"]]),
        patch("app.worker_main.periodic.started_periodic_unhealthy", return_value=["reminders"]),
        patch("app.worker_main.write_stale_schedulers", side_effect=stalled),
    ):
        dead = await asyncio.wait_for(wait_for_stop_or_death(asyncio.Event(), 0.001), timeout=3)
    assert cancelled.is_set()
    assert dead == ["jobs"]
