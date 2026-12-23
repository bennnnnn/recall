import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.aio import gather_or_cancel
from app.core.db import SessionLocal
from app.core.jobs.beacon import JobsProblem, jobs_problem
from app.core.redis import get_redis_client
from app.core.unavailable import unavailable_response

logger = logging.getLogger(__name__)
router = APIRouter()

# Fly's check timeout is 5s (fly.toml). Each probe answers well inside it, so a
# stalled dependency reports as down or degraded instead of timing the whole
# check out. A stalled Redis used to hold this endpoint for the 5s Redis socket
# timeout, failing readiness on every machine at once.
READY_DB_TIMEOUT_SECONDS = 3.0
READY_REDIS_TIMEOUT_SECONDS = 1.0
# How long one process keeps the answer of /health/dependencies, which every phone asks.
DEPENDENCY_CHECK_TTL_SECONDS = 5.0
# How long one process keeps /health/ready's database and Redis answers ("degraded" may
# outlast a Redis recovery by as long). The route is public: a probe
# per call let anyone hold a pooled connection per request. Fly checks every 20 s (fly.toml), so an
# answer at most this old still drains a Machine within one check.
READY_CHECK_TTL_SECONDS = 3.0
# /health/worker reads the worker's beacon and the oldest waiting job (a few Redis reads),
# well inside a monitor's timeout, at most once per process per window.
WORKER_CHECK_TIMEOUT_SECONDS = 2.0
WORKER_CHECK_TTL_SECONDS = 15.0


async def database_answers() -> bool:
    """Postgres answers ``SELECT 1`` within its limit. The error is never shown."""
    try:
        async with asyncio.timeout(READY_DB_TIMEOUT_SECONDS):
            async with SessionLocal() as session:
                await session.execute(text("SELECT 1"))
    except Exception as exc:
        # The class only: the message may carry a connection string.
        logger.warning("health: postgres did not answer (%s)", type(exc).__name__)
        return False
    return True


async def redis_answers() -> bool:
    """Redis answers PING within its limit. The error is never shown."""
    try:
        async with asyncio.timeout(READY_REDIS_TIMEOUT_SECONDS):
            await get_redis_client().ping()
    except Exception as exc:
        logger.warning("health: redis did not answer (%s)", type(exc).__name__)
        return False
    return True


async def both_answer() -> bool:
    database, redis = await gather_or_cancel(database_answers(), redis_answers())
    return database and redis


class DependencyCheck[T]:
    """A health probe's answer, probed at most once per ``ttl_seconds``.

    Each phone asks on launch, on each return and while its banner shows: a probe per
    request would take a pooled database connection per phone, most of all while the
    database struggles. A caller inside the window gets the last answer, and callers
    while a probe is out wait for that one. The answer is this process's alone.
    """

    def __init__(
        self,
        probe: Callable[[], Awaitable[T]],
        *,
        ttl_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._probe = probe
        self._ttl = ttl_seconds
        # A test sets its own clock here, never ``time.monotonic`` for the whole process.
        self._clock = clock
        self._answer: tuple[float, T] | None = None
        self._running: asyncio.Task[T] | None = None

    async def answers(self) -> T:
        if self._answer is not None and self._clock() - self._answer[0] < self._ttl:
            return self._answer[1]
        if self._running is None:
            self._running = asyncio.create_task(self._run())
        # A caller that hangs up does not cancel the probe the others wait for.
        return await asyncio.shield(self._running)

    async def _run(self) -> T:
        try:
            answer = await self._probe()
            self._answer = (self._clock(), answer)
            return answer
        finally:
            self._running = None


async def worker_problem() -> JobsProblem | Literal["redis_unreachable"] | None:
    """Why the worker is not running jobs, as Redis shows it; None when it is.

    Read from Redis, not from the worker: a worker that died or hung answers nothing.
    The error is never shown.
    """
    try:
        async with asyncio.timeout(WORKER_CHECK_TIMEOUT_SECONDS):
            problem = await jobs_problem(get_redis_client(), time.time())
    except Exception as exc:
        logger.warning("health: worker check could not read redis (%s)", type(exc).__name__)
        return "redis_unreachable"
    if problem is not None:
        logger.warning("health: worker check failed (%s)", problem)
    return problem


DEPENDENCY_CHECK = DependencyCheck(both_answer, ttl_seconds=DEPENDENCY_CHECK_TTL_SECONDS)
READY_CHECK = DependencyCheck(database_answers, ttl_seconds=READY_CHECK_TTL_SECONDS)
# Its Redis half the same way: a probe, and while Redis is down a warning, per call of a
# public route let anyone grow the log as fast as they asked (review of #2832).
READY_REDIS_CHECK = DependencyCheck(redis_answers, ttl_seconds=READY_CHECK_TTL_SECONDS)
WORKER_CHECK = DependencyCheck(worker_problem, ttl_seconds=WORKER_CHECK_TTL_SECONDS)


@router.get("/health")
async def health() -> dict[str, str]:
    """Liveness — process is up. Do not couple this to Redis or Postgres."""
    return {"status": "ok"}


@router.get("/health/ready")
async def ready() -> dict[str, str]:
    """Readiness — Postgres can take traffic.

    Redis is reported but not required. A Redis blip must not drain the Fly
    fleet; chat/quota already fail closed per request. Both answers are this process's,
    at most ``READY_CHECK_TTL_SECONDS`` old (``READY_CHECK``, ``READY_REDIS_CHECK``).
    """
    if not await READY_CHECK.answers():
        # Don't leak the underlying exception text (it may include connection
        # strings or internal details) — just signal not ready.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Dependency check failed",
        )
    return {"status": "ok", "redis": "ok" if await READY_REDIS_CHECK.answers() else "degraded"}


@router.get("/health/dependencies")
async def dependencies() -> JSONResponse:
    """Postgres and Redis both answer: what the phone's connection check reads.

    /health answers 200 while either is down and every read fails, so the phone found the
    API "online" through an outage. Fly's checks read /health and /health/ready, not this:
    a Redis blip still drains no Machine. Down, it answers as every outage does (the code
    ``unavailable``, core/unavailable.py).
    """
    headers = {"Cache-Control": "no-store"}
    if await DEPENDENCY_CHECK.answers():
        return JSONResponse({"status": "ok"}, headers=headers)
    response = unavailable_response()
    response.headers.update(headers)
    return response


@router.get("/health/worker")
async def worker() -> JSONResponse:
    """The worker runs jobs: what the outside monitor reads to page when it stops.

    The worker has no public URL, and its own check (``app/worker_health.py``) only shows
    in Fly. This reads what every jobs loop writes to Redis (``core/jobs/beacon.py``): 503
    when none wrote for three minutes, when the oldest waiting job waited ten, when a
    scheduler went quiet for two (``schedulers_stale``), or when Redis does not answer. No
    Fly check reads it: a stopped worker must page someone, never take the API's Machines
    out of service.
    """
    headers = {"Cache-Control": "no-store"}
    problem = await WORKER_CHECK.answers()
    if problem is None:
        return JSONResponse({"status": "ok"}, headers=headers)
    return JSONResponse({"status": "down", "problem": problem}, status_code=503, headers=headers)
