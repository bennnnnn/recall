"""What a machine is running short of: the event loop, the DB pool, threads, SymPy, Redis.

Nothing measured these, so a blocked loop, an exhausted pool or a starved executor
showed only as user-visible timeouts and "Dependency unavailable" lines. A heartbeat
task sleeps 100 ms at a time and records how late it wakes (the loop's lag); every
minute the worst lag and the pools' fill are logged at INFO, and at WARNING (with a
Sentry message) when the loop lagged past 250 ms or the DB pool ran full.

A machine that sleeps (a laptop lid, a suspended VM) wakes the heartbeat minutes late
with nothing stalled: the loop's clock counted the sleep (600 to 977 s "lag" from a dev
Mac, Sentry RECALL-API-2). Each tick is timed on two clocks, one that stops while the
machine sleeps and one that runs on; a tick whose clocks part by more than
``SUSPEND_GAP_S`` slept, and its lag is none. Lag is measured on the clock that stops,
so a stall of any length, seconds or minutes, still reports.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
import time
from collections.abc import Callable, Mapping
from typing import Any

from app.core import sentry

logger = logging.getLogger(__name__)

_TICK_S = 0.1
_REPORT_EVERY_S = 60.0
LAG_ALERT_MS = 250.0
# Two clocks parting by this much over one tick: the machine slept through it.
SUSPEND_GAP_S = 1.0

_task: asyncio.Task[None] | None = None


def _db_pool() -> dict[str, int]:
    from app.core.db import engine

    pool: Any = engine.pool
    checked_out = int(pool.checkedout()) if hasattr(pool, "checkedout") else 0
    capacity = int(pool.size()) + max(0, int(getattr(pool, "_max_overflow", 0)))
    return {"db_checked_out": checked_out, "db_capacity": capacity}


def _default_executor_queue() -> int | None:
    executor = getattr(asyncio.get_running_loop(), "_default_executor", None)
    queue = getattr(executor, "_work_queue", None)
    return queue.qsize() if queue is not None else None


def _sympy_free() -> int | None:
    from app.core.sympy_executor import get_sympy_executor

    return get_sympy_executor().free_slots()


def _documents_free() -> int | None:
    from app.core.document_executor import get_document_executor

    return get_document_executor().free_slots()


def _blocking_running() -> dict[str, int]:
    from app.core import blocking

    return {kind: count for kind, count in blocking.running().items() if count}


def _redis_in_use() -> int | None:
    from app.core.redis import get_redis_client

    pool = get_redis_client().connection_pool
    in_use = getattr(pool, "_in_use_connections", None)
    return len(in_use) if in_use is not None else None


_PROBES: tuple[tuple[str, Callable[[], object]], ...] = (
    ("executor_queue", _default_executor_queue),
    ("blocking_running", _blocking_running),
    ("sympy_free", _sympy_free),
    ("documents_free", _documents_free),
    ("redis_in_use", _redis_in_use),
)
# Gauges a product module owns (open chat sockets), handed in at start-up: core
# does not import modules.
_extra_probes: dict[str, Callable[[], object]] = {}


def snapshot() -> dict[str, object]:
    """The pools' fill right now; a probe that fails is left out, never raised."""
    values: dict[str, object] = {}
    try:
        values.update(_db_pool())
    except Exception:
        logger.debug("db pool probe failed", exc_info=True)
    for name, probe in (*_PROBES, *_extra_probes.items()):
        try:
            value = probe()
        except Exception:
            logger.debug("%s probe failed", name, exc_info=True)
            continue
        if value is not None:
            values[name] = value
    return values


def report(max_lag_ms: float) -> dict[str, object]:
    """Log one report; warn when the loop lagged or the DB pool ran full."""
    values = {"loop_lag_max_ms": round(max_lag_ms, 1), **snapshot()}
    line = " ".join(f"{key}={value}" for key, value in values.items())
    checked_out, capacity = values.get("db_checked_out"), values.get("db_capacity")
    pool_full = (
        isinstance(checked_out, int) and isinstance(capacity, int) and checked_out >= capacity
    )
    if max_lag_ms >= LAG_ALERT_MS or pool_full:
        logger.warning("Saturation: %s", line)
        reason = "event loop lag" if max_lag_ms >= LAG_ALERT_MS else "DB pool full"
        sentry.report_message(f"Saturation: {reason}", level="warning")
    else:
        logger.info("Saturation: %s", line)
    return values


def clock_names(platform: str = sys.platform) -> tuple[str, str] | None:
    """The ``time`` clocks a tick is timed on: (one that stops while the machine sleeps, one
    that runs on). macOS: uptime, then monotonic (which counts sleep there). Linux:
    monotonic (which stops in a suspend there), then boot time. None elsewhere."""
    if platform == "darwin":
        return "CLOCK_UPTIME_RAW", "CLOCK_MONOTONIC"
    if platform.startswith("linux"):
        return "CLOCK_MONOTONIC", "CLOCK_BOOTTIME"
    return None


_CLOCK_IDS = tuple(getattr(time, name) for name in clock_names() or ())


def _now(
    read: Callable[[int], float] = time.clock_gettime, ids: tuple[int, ...] = _CLOCK_IDS
) -> tuple[float, float]:
    """(awake, running) seconds now, read from the clocks ``ids`` names in that order;
    elsewhere the monotonic and the wall clock."""
    if ids:
        return read(ids[0]), read(ids[1])
    return time.monotonic(), time.time()


def tick_lag_ms(
    started: tuple[float, float], ended: tuple[float, float], tick_s: float = _TICK_S
) -> float | None:
    """How late one tick of ``tick_s`` woke, in ms, from its (awake, running) clock
    readings at the start and end; None when the machine slept through it (the module note)."""
    awake = ended[0] - started[0]
    running = ended[1] - started[1]
    lag = awake - tick_s
    if running - awake > SUSPEND_GAP_S:
        return None
    return max(0.0, lag) * 1000


async def monitor_loop(
    now: Callable[[], tuple[float, float]] = _now,
    tick_s: float = _TICK_S,
    report_every_s: float = _REPORT_EVERY_S,
) -> None:
    """The heartbeat: ticks of ``tick_s`` timed on ``now``'s two clocks, a report every
    ``report_every_s``."""
    loop = asyncio.get_running_loop()
    max_lag_ms = 0.0
    next_report = loop.time() + report_every_s
    while True:
        started = now()
        await asyncio.sleep(tick_s)
        lag_ms = tick_lag_ms(started, now(), tick_s)
        if lag_ms is None:
            logger.info("Saturation: the machine slept; that tick is no loop lag")
        else:
            max_lag_ms = max(max_lag_ms, lag_ms)
        if loop.time() >= next_report:
            report(max_lag_ms)
            max_lag_ms = 0.0
            next_report = loop.time() + report_every_s


def start_saturation_monitor(probes: Mapping[str, Callable[[], object]] | None = None) -> None:
    """Start the heartbeat on this process's loop (idempotent); ``probes`` adds gauges."""
    global _task
    _extra_probes.update(probes or {})
    if _task is None or _task.done():
        _task = asyncio.create_task(monitor_loop(), name="saturation_monitor")


async def stop_saturation_monitor() -> None:
    global _task
    if _task is None:
        return
    _task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await _task
    _task = None
