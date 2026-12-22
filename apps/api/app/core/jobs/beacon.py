"""The worker's beacon: when a jobs loop last ran, kept in Redis for any process to read.

The worker's own check (``app/worker_health.py``) lives on the worker Machine: Fly shows it,
but nothing outside Fly reads it, so a stopped worker paged no one. Each jobs loop writes
the time here every ``BEACON_INTERVAL_S``, and the worker's watchdog (``worker_main``) the
schedulers that went quiet (a reminder cycle hung while the jobs loop runs on); the API's
``/health/worker`` (routers/health.py) reads both, and the outside monitor that watches the
API watches the worker through it.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Sequence
from typing import Literal
from uuid import uuid4

from redis.asyncio import Redis

from app.core.jobs.admin import BACKLOG_AGE_ALERT_S, oldest_undelivered_age_s
from app.core.redis import redis_failure_level

logger = logging.getLogger("app.core.jobs")

BEACON_KEY = "recall:jobs:worker:beacon"
# Each overlapping watchdog owns one entry scored by its expiry time.
STALE_WORKERS_KEY = "recall:jobs:worker:stale_watchdogs"


def _machine_worker_id() -> str:
    """This worker's name in that set: its Fly Machine, so a worker restarted on the same
    Machine (a deploy, a crash) owns, and on its first look clears, what its last run
    noted; a process with no Machine (local, tests) gets its own."""
    return os.environ.get("FLY_MACHINE_ID", "").strip() or uuid4().hex


_WORKER_ID = _machine_worker_id()
BEACON_INTERVAL_S = 30.0
# Six beats missed: no jobs loop ran for three minutes (a crash, a hang, or no worker
# deployed). The key expires then too, so a worker that stopped leaves none behind.
BEACON_STALE_S = 180

JobsProblem = Literal["worker_silent", "schedulers_stale", "jobs_waiting"]


async def write_beacon(redis: Redis, now: float | None = None) -> None:
    """Note that a jobs loop runs now. Never raises into the loop."""
    at = time.time() if now is None else now
    try:
        await redis.set(BEACON_KEY, f"{at:.3f}", ex=BEACON_STALE_S)
    except Exception as exc:
        logger.log(redis_failure_level(exc), "worker beacon write failed", exc_info=True)


async def write_stale_schedulers(
    redis: Redis, stale: Sequence[str], *, worker_id: str = _WORKER_ID, now: float | None = None
) -> bool:
    """Note the schedulers that went quiet, or that none did; whether Redis took it. Never
    raises into the watchdog, which tries again on its next look when Redis did not.

    Each report keeps the note ``BEACON_STALE_S``, as long as the beacon: a worker that
    stopped while one was quiet leaves its note at most that long after its last report.
    The same worker back on its Machine clears it on its first look; a worker on another
    Machine cannot, so there it may still read ``schedulers_stale`` until it expires.
    """
    try:
        if stale:
            at = time.time() if now is None else now
            await redis.zadd(STALE_WORKERS_KEY, {worker_id: at + BEACON_STALE_S})
            await redis.expire(STALE_WORKERS_KEY, BEACON_STALE_S)
            await redis.zremrangebyscore(STALE_WORKERS_KEY, "-inf", at)
        else:
            await redis.zrem(STALE_WORKERS_KEY, worker_id)
    except Exception as exc:
        logger.log(redis_failure_level(exc), "worker scheduler note failed", exc_info=True)
        return False
    return True


async def beacon_age_s(redis: Redis, now: float) -> float | None:
    """Seconds since a jobs loop last ran, or None when none ran within ``BEACON_STALE_S``."""
    raw = await redis.get(BEACON_KEY)
    if raw is None:
        return None
    try:
        return max(0.0, now - float(raw))
    except (TypeError, ValueError):
        return None


async def jobs_problem(redis: Redis, now: float) -> JobsProblem | None:
    """Why jobs are not being run, read from Redis alone; None when they are.

    ``worker_silent``: no jobs loop ran for ``BEACON_STALE_S``. ``schedulers_stale``: the
    jobs loop runs, but a scheduler (reminder pushes, engagement, billing) stopped checking
    in. ``jobs_waiting``: the oldest job no worker has taken waited ``BACKLOG_AGE_ALERT_S``,
    the same age the worker's own queue report warns at (``admin.report_queue_metrics``),
    here read without the worker. Redis errors propagate: the caller says Redis is
    unreachable.
    """
    age = await beacon_age_s(redis, now)
    if age is None or age >= BEACON_STALE_S:
        return "worker_silent"
    if await redis.zcount(STALE_WORKERS_KEY, f"({now}", "+inf"):
        return "schedulers_stale"
    waited = await oldest_undelivered_age_s(redis, now)
    if waited is not None and waited >= BACKLOG_AGE_ALERT_S:
        return "jobs_waiting"
    return None
