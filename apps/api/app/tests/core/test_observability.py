"""What production logs and Sentry can see: levels, ids on every line, saturation."""

from __future__ import annotations

import logging
import sys
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient

from app.core import deps, saturation
from app.core.log_context import (
    bound_log_ids,
    current_log_ids,
    new_turn_id,
    origin_ids,
    request_id_context,
)
from app.core.logging import _JsonFormatter, _RequestIdFormatter, setup_logging
from app.core.request_id import RequestIdMiddleware
from app.models.orm import User


@pytest.fixture
def restore_root_level():
    root = logging.getLogger()
    level, handlers = root.level, list(root.handlers)
    yield
    root.setLevel(level)
    root.handlers[:] = handlers


@pytest.mark.parametrize(("configured", "expected"), [("DEBUG", 10), ("warning", 30), ("nope", 20)])
def test_setup_logging_honours_log_level(
    restore_root_level, configured: str, expected: int
) -> None:
    """The root level was fixed at INFO, so 91 DEBUG-only failures could never be seen."""
    setup_logging(level=configured)
    assert logging.getLogger().level == expected


def _record(message: str = "Chat stream failed") -> logging.LogRecord:
    return logging.LogRecord("app.chat", logging.ERROR, __file__, 1, message, (), None)


def test_a_line_inside_a_turn_names_its_chat_and_turn() -> None:
    with bound_log_ids(chat_id="c-1", turn="t-1"), bound_log_ids(user_id="u-1"):
        line = _RequestIdFormatter().format(_record())
        payload = _JsonFormatter().format(_record())
    assert "chat_id=c-1 turn=t-1 user_id=u-1" in line
    assert '"chat_id":"c-1"' in payload and '"turn":"t-1"' in payload
    assert current_log_ids() == {}


def test_turn_ids_are_short_and_distinct() -> None:
    ids = {new_turn_id() for _ in range(100)}
    assert len(ids) == 100 and all(len(i) == 12 for i in ids)


def test_saturation_warns_on_loop_lag(caplog: pytest.LogCaptureFixture) -> None:
    with (
        patch.object(saturation, "snapshot", return_value={"db_checked_out": 1, "db_capacity": 30}),
        patch("app.core.saturation.sentry.report_message") as alert,
        caplog.at_level(logging.INFO, logger="app.core.saturation"),
    ):
        saturation.report(10.0)
        saturation.report(400.0)
    levels = [r.levelname for r in caplog.records]
    assert levels == ["INFO", "WARNING"]
    assert "loop_lag_max_ms=400.0" in caplog.records[-1].getMessage()
    alert.assert_called_once()


@pytest.mark.parametrize(
    "awake, running, lag_ms",
    [
        (0.1, 0.1, 0.0),  # on time
        (2.1, 2.1, 2000.0),  # a real stall of two seconds still reports
        (30.1, 30.1, 30000.0),  # so does a long one
        (0.1, 977.0, None),  # the machine slept: the awake clock stopped, the other ran on
        (3.0, 640.0, None),  # it stalled a little, then slept: still a sleep
        (600.1, 600.1, 600000.0),  # a stall of minutes, awake throughout, reports too
    ],
)
def test_saturation_tick_lag_ignores_a_sleeping_machine(
    awake: float, running: float, lag_ms: float | None
) -> None:
    measured = saturation.tick_lag_ms((100.0, 500.0), (100.0 + awake, 500.0 + running))
    assert measured == (None if lag_ms is None else pytest.approx(lag_ms))


def test_saturation_reads_a_clock_that_stops_in_sleep_and_one_that_runs_on() -> None:
    # macOS's monotonic clock counts sleep and its uptime clock does not; on Linux the
    # monotonic clock stops in a suspend and boot time counts it. Swapped, a sleep is lag.
    assert saturation.clock_names("darwin") == ("CLOCK_UPTIME_RAW", "CLOCK_MONOTONIC")
    assert saturation.clock_names("linux") == ("CLOCK_MONOTONIC", "CLOCK_BOOTTIME")
    assert saturation.clock_names("win32") is None
    import time

    names = saturation.clock_names()
    assert saturation._CLOCK_IDS == tuple(getattr(time, name) for name in names or ())
    # Read in that order: (awake, running), each from its own clock.
    readings = {1: 10.0, 2: 99.0}
    assert saturation._now(readings.__getitem__, (1, 2)) == (10.0, 99.0)


async def test_saturation_monitor_reports_a_stall_and_not_a_sleep() -> None:
    import asyncio

    # Per tick: (awake, running) at its start, then at its end.
    readings = iter([(0.0, 0.0), (0.1, 900.0), (1.0, 901.0), (2.6, 902.6)])
    reported: list[float] = []

    def report(max_lag_ms: float) -> dict[str, object]:
        reported.append(max_lag_ms)
        if len(reported) == 2:
            raise asyncio.CancelledError
        return {}

    with patch.object(saturation, "report", report), pytest.raises(asyncio.CancelledError):
        await saturation.monitor_loop(lambda: next(readings), tick_s=0.0, report_every_s=0.0)
    assert reported == [0.0, pytest.approx(1600.0)]


def test_saturation_warns_when_the_db_pool_is_full(caplog: pytest.LogCaptureFixture) -> None:
    with (
        patch.object(
            saturation, "snapshot", return_value={"db_checked_out": 30, "db_capacity": 30}
        ),
        patch("app.core.saturation.sentry.report_message"),
        caplog.at_level(logging.INFO, logger="app.core.saturation"),
    ):
        saturation.report(5.0)
    assert caplog.records[-1].levelname == "WARNING"


async def test_saturation_snapshot_reads_the_real_pools() -> None:
    values: dict[str, Any] = saturation.snapshot()
    assert "db_checked_out" in values and "db_capacity" in values
    assert values["db_capacity"] > 0


async def test_a_job_s_lines_name_the_job(
    fake_redis: Any, caplog: pytest.LogCaptureFixture
) -> None:
    from app.core import jobs
    from app.core.config import Settings
    from app.core.jobs import queue, worker

    async def handler(_settings: Settings, _payload: dict[str, Any]) -> None:
        logging.getLogger("app.test.job").warning("job says hi %s", current_log_ids())

    with patch.dict(queue._HANDLERS):
        jobs.register("hello-job", handler)
        await worker._ensure_group(fake_redis)
        fields = {"type": "hello-job", "payload": "{}"}
        entry_id = await fake_redis.xadd(jobs.JOBS_STREAM, fields)
        with caplog.at_level(logging.WARNING, logger="app.test.job"):
            await worker._process_entries(fake_redis, Settings(), [(entry_id, fields)])
    said = [r.getMessage() for r in caplog.records if r.name == "app.test.job"]
    assert said and "'job_type': 'hello-job'" in said[0] and entry_id in said[0]


async def test_a_job_s_lines_carry_the_turn_that_queued_it(
    fake_redis: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """A title or a memory that never came was found by nothing: the worker's lines named
    only the job. They carry the turn's ids, through a dead letter and its replay too."""
    from app.core import jobs
    from app.core.config import Settings
    from app.core.jobs import admin, queue, worker

    runs: list[dict[str, str]] = []

    async def handler(_settings: Settings, _payload: dict[str, Any]) -> None:
        runs.append(current_log_ids())
        if len(runs) == 1:
            raise jobs.JobGaveUpError("the model never answered")

    async def run_next() -> None:
        entry_id, fields = (await fake_redis.xrange(jobs.JOBS_STREAM))[-1]
        await worker._process_entries(fake_redis, Settings(), [(entry_id, fields)])

    ids = {"user_id": "u-1", "chat_id": "c-1", "turn": "t-1", "message": "m-1"}
    with patch.dict(queue._HANDLERS):
        jobs.register("hello-job", handler)
        await worker._ensure_group(fake_redis)
        token = request_id_context.set("r-1")
        try:
            with bound_log_ids(**ids, transport="ws"):
                await jobs.enqueue(fake_redis, "hello-job", {})
        finally:
            request_id_context.reset(token)
        with caplog.at_level(logging.INFO, logger="app.core.jobs"):
            await run_next()
            assert await admin.replay_dlq(fake_redis) == 1
            await run_next()
    assert len(runs) == 2
    for seen in runs:
        assert ids.items() <= seen.items() and seen["request_id"] == "r-1"
        assert "transport" not in seen and seen["job_type"] == "hello-job"
    done = [r.getMessage() for r in caplog.records if r.getMessage().startswith("job_done")]
    assert ["outcome=gave_up" in done[0], "outcome=ok" in done[1]] == [True, True]


@pytest.mark.parametrize("raw", [None, "", "not json", "[1]", '{"turn":3}', '{"turn":"a b\\n"}'])
def test_a_malformed_origin_names_nothing(raw: str | None) -> None:
    assert origin_ids(raw) == {}


def test_a_line_from_a_request_never_forges_another_line() -> None:
    """CodeQL py/log-injection: a newline in a logged value is written escaped, as the JSON
    formatter writes it; a traceback after the message keeps its lines."""
    record = logging.LogRecord(
        "app.chat", logging.ERROR, __file__, 1, "user said %s", ("hi\nERROR forged\r",), None
    )
    try:
        raise ValueError("boom")
    except ValueError:
        record.exc_info = sys.exc_info()
    line = _RequestIdFormatter().format(record)
    first, *traceback = line.split("\n")
    assert first.endswith(r"user said hi\nERROR forged\r")
    assert traceback and traceback[-1] == "ValueError: boom"


async def test_a_signed_in_request_s_lines_name_its_user(caplog: pytest.LogCaptureFixture) -> None:
    """The access line runs in the middleware, above the route: a user's failing calls were
    found by nothing but the time."""
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    user = User(id=uuid4(), plan="free")

    async def signed_in() -> User:
        return deps._spending(user)

    async def me() -> dict[str, str]:
        return {}

    app.add_api_route("/me", me, dependencies=[Depends(signed_in)])

    seen: list[str | None] = []
    handler = logging.Handler()
    handler.emit = lambda record: seen.append(  # type: ignore[method-assign]
        current_log_ids().get("user_id")
    )
    access = logging.getLogger("app.http")
    access.addHandler(handler)
    try:
        with caplog.at_level(logging.INFO, logger="app.http"):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
                assert (await client.get("/me")).status_code == 200
    finally:
        access.removeHandler(handler)
    assert seen == [str(user.id)]
