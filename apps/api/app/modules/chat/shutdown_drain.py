"""A stopping API machine lets its chat turns finish before it stops them.

At SIGINT/SIGTERM (a deploy, a restart) uvicorn closes every chat socket with 1012
and waits up to ``--timeout-graceful-shutdown`` (30 s) for the handlers. A turn whose
socket closed keeps running and saves, as any dropped connection's turn does, and the
phone reloads the chat until the reply lands (about 30 s, ``DROPPED_TURN_POLLS``); an
SSE stream stays open and finishes on screen. So each turn gets ``FINISH_SECONDS`` to
end on its own. Those still running then are stopped as the user's Stop would stop
them (each partial reply saved, ``completion: "interrupted"``, its lock released),
with ``SAVE_SECONDS`` to save inside uvicorn's wait. Stopping every turn at the
signal, as before, cut every reply in progress on every deploy.
"""

from __future__ import annotations

import asyncio
import logging

from app.modules.chat.finalize.finalize_registry import inflight_streams, stop_inflight_streams

logger = logging.getLogger(__name__)

# FINISH + SAVE stays under uvicorn's 30 s graceful wait (app/tests/test_deploy_config.py).
FINISH_SECONDS = 20.0
SAVE_SECONDS = 8.0

_drain: asyncio.Task[None] | None = None


async def drain_inflight_streams(
    finish_seconds: float = FINISH_SECONDS, save_seconds: float = SAVE_SECONDS
) -> None:
    """Wait for the running turns, then stop the ones still running and wait for their saves."""
    running = inflight_streams()
    if not running:
        return
    logger.info(
        "Stop signal: letting %d chat turn(s) finish (up to %.0fs)", len(running), finish_seconds
    )
    _finished, still = await asyncio.wait(running, timeout=finish_seconds)
    if not still:
        return
    stop_inflight_streams()
    _saved, unsaved = await asyncio.wait(still, timeout=save_seconds)
    if unsaved:
        logger.warning("%d chat turn(s) still saving at the end of the drain", len(unsaved))


def begin_stream_drain() -> None:
    """The stop signal's hook (``core.shutdown.on_stop``): start the drain once."""
    global _drain
    if _drain is not None and not _drain.done():
        return
    _drain = asyncio.get_running_loop().create_task(
        drain_inflight_streams(), name="chat-stream-drain"
    )


async def wait_for_stream_drain() -> None:
    """Lifespan shutdown: the drain ends before the pools it saves through close."""
    if _drain is not None and not _drain.done():
        await _drain
