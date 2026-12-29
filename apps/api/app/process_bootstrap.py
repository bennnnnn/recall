"""Shared API/worker process initialization and worker runtime wiring."""

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable

from app.background import (
    analytics_retention_scheduler,
    billing_reconcile_scheduler,
    data_retention_scheduler,
    engagement_push_scheduler,
    push_scheduler,
)
from app.background import handlers as job_handlers
from app.core import blocking, jobs, shutdown
from app.core.background_tasks import drain_background_tasks
from app.core.config import Settings, validate_production_settings
from app.core.db import engine, warmup_db_pool
from app.core.document_executor import shutdown_document_executor
from app.core.logging import setup_logging
from app.core.preload import load_packages
from app.core.redis import get_jobs_redis_client, get_redis_client
from app.core.redis_policy import check_eviction_policy
from app.core.saturation import start_saturation_monitor, stop_saturation_monitor
from app.core.sentry import init_sentry
from app.core.sympy_executor import shutdown_sympy_executor, warm_sympy_pool
from app.gateways import email_gateway
from app.gateways.http_client import aclose_pooled_clients
from app.gateways.mcp.registry import register
from app.models.model_removal import check_routing_lanes
from app.modules.attachments import reaper as attachment_orphan_reaper
from app.modules.chat.shutdown_drain import begin_stream_drain, wait_for_stream_drain
from app.modules.chat.transport.ws_limits import open_socket_count
from app.modules.chat.turn_prep.reading import warm_pool_worker
from app.modules.images.gen_tool import ImageGenAdapter
from app.modules.images.search_tool import ImageSearchAdapter
from app.modules.math.sympy_tool import SympyAdapter
from app.modules.memory.recall_tool import RecallChatsAdapter
from app.modules.web_search import WebSearchAdapter

logger = logging.getLogger(__name__)

VALID_PROCESS_ROLES = frozenset({"all", "api", "worker"})

_Start = Callable[[Settings], Awaitable[None]]
_Stop = Callable[[], Awaitable[None]]


def validate_process_role(settings: Settings) -> str:
    role = settings.process_role.strip().lower()
    if role not in VALID_PROCESS_ROLES:
        raise RuntimeError(
            f"Invalid PROCESS_ROLE={settings.process_role!r}; "
            f"expected one of {sorted(VALID_PROCESS_ROLES)}"
        )
    return role


def setup_mcp_adapters(settings: Settings) -> None:
    """Register each module's model tools with the tool loop's registry (``gateways/mcp``)."""
    register(WebSearchAdapter(settings))
    if settings.chat_history_rag_enabled:
        register(RecallChatsAdapter(settings))
    if settings.math_tools_enabled:
        register(SympyAdapter(settings))
    if settings.image_generation_enabled:
        register(ImageGenAdapter(settings))
    if settings.image_search_enabled:
        register(ImageSearchAdapter(settings))


# What a turn reads, solves and finishes with (0.5 s and 15 MB, measured 2026-12-29).
_TURN_PACKAGES = tuple(
    f"app.modules.{name}" for name in ("math", "physics", "chemistry", "money", "todos", "chat")
)


def load_turn_modules() -> None:
    """What a turn uses, so no user's first reply waits for it on the event loop."""
    load_packages(_TURN_PACKAGES)


async def initialize_process(settings: Settings) -> None:
    setup_logging(json_output=settings.environment == "production", level=settings.log_level)
    init_sentry(settings)
    validate_production_settings(settings)
    await check_eviction_policy(get_redis_client(), settings)
    # A lane naming a model the catalog dropped would fail turns, not the deploy.
    check_routing_lanes()
    email_gateway.warn_if_unavailable(settings)
    role = validate_process_role(settings)
    setup_mcp_adapters(settings)
    await warmup_db_pool()
    start_saturation_monitor({"sockets": open_socket_count})
    if role in ("all", "api"):
        load_turn_modules()
        await warm_sympy_pool(warm_pool_worker)
        install_chat_stop_on_signal()


def install_chat_stop_on_signal() -> None:
    """At SIGINT/SIGTERM, drain in-flight chat turns (``modules/chat/shutdown_drain``).

    uvicorn only runs the lifespan shutdown after its graceful wait; by then the
    machine is about to be killed. Started at the signal, the drain lets each turn
    finish, then stops the ones still running the way the user's Stop does, so every
    reply is saved and its chat's prepare lock released inside that wait (deploy: Fly
    ``kill_timeout`` 45s, uvicorn ``--timeout-graceful-shutdown`` 30s).
    """
    shutdown.on_stop(begin_stream_drain)
    shutdown.install_signal_hook(asyncio.get_running_loop())


def _schedulers() -> tuple[tuple[_Start, _Stop], ...]:
    """Every periodic scheduler the worker runs, as (start, stop), in start order.

    A new scheduler is one row here (its cycle uses ``background.periodic``).
    Read at call time, so each module's functions stay patchable.
    """
    return (
        (push_scheduler.start_push_scheduler, push_scheduler.stop_push_scheduler),
        (
            engagement_push_scheduler.start_engagement_push_scheduler,
            engagement_push_scheduler.stop_engagement_push_scheduler,
        ),
        (attachment_orphan_reaper.start_orphan_reaper, attachment_orphan_reaper.stop_orphan_reaper),
        (
            billing_reconcile_scheduler.start_billing_reconcile_scheduler,
            billing_reconcile_scheduler.stop_billing_reconcile_scheduler,
        ),
        (
            analytics_retention_scheduler.start_analytics_retention_scheduler,
            analytics_retention_scheduler.stop_analytics_retention_scheduler,
        ),
        (
            data_retention_scheduler.start_data_retention_scheduler,
            data_retention_scheduler.stop_data_retention_scheduler,
        ),
    )


async def start_worker_runtime(settings: Settings) -> None:
    job_handlers.register_all()
    await jobs.start_worker(settings)
    for start, _stop in _schedulers():
        await start(settings)


async def stop_worker_runtime() -> None:
    await jobs.stop_worker()
    for _start, stop in _schedulers():
        await stop()


async def shutdown_process(
    *,
    stop_worker: bool,
    drain_before_stop: bool = True,
) -> None:
    """Stop the process's work, then close every pool it holds.

    Each step runs on its own: one that raises is logged and the rest still run,
    so a failed Redis close never leaves the DB engine or HTTP pools open.
    """
    # Already done at the signal when the hook is installed; a no-op then.
    shutdown.begin_stop()
    await _shutdown_step("chat streams", wait_for_stream_drain)
    await _shutdown_step("saturation monitor", stop_saturation_monitor)
    if stop_worker and not drain_before_stop:
        await _shutdown_step("worker runtime", stop_worker_runtime)
    await _shutdown_step("background tasks", lambda: drain_background_tasks(timeout_seconds=10.0))
    if stop_worker and drain_before_stop:
        await _shutdown_step("worker runtime", stop_worker_runtime)
    await _shutdown_step("sympy executor", shutdown_sympy_executor)
    await _shutdown_step("document executor", shutdown_document_executor)
    await _shutdown_step("blocking executor", blocking.shutdown)
    await _shutdown_step("db engine", engine.dispose)
    await _shutdown_step("redis", lambda: get_redis_client().aclose())
    # The worker's long-poll client (the API never makes one).
    if get_jobs_redis_client.cache_info().currsize:
        await _shutdown_step("jobs redis", lambda: get_jobs_redis_client().aclose())
    await _shutdown_step("http pools", aclose_pooled_clients)


async def _shutdown_step(name: str, step: Callable[[], object]) -> None:
    """Run one shutdown step (sync or async); log a failure instead of raising it."""
    try:
        result = step()
        if inspect.isawaitable(result):
            await result
    except Exception:
        logger.exception("Shutdown step %r failed; continuing", name)
