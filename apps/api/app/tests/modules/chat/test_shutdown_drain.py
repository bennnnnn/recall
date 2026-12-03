"""A stopping machine lets its chat turns finish, then stops the rest (shutdown_drain)."""

from __future__ import annotations

import asyncio
import contextlib
from uuid import uuid4

import pytest

from app.modules.chat import shutdown_drain
from app.modules.chat.finalize import finalize_registry


@pytest.fixture(autouse=True)
def _fresh_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutdown_drain, "_drain", None)
    monkeypatch.setattr(finalize_registry, "_inflight", {})
    monkeypatch.setattr(finalize_registry, "_stops", {})


def _turn(finish: asyncio.Event, stops: list[str], name: str) -> asyncio.Task[None]:
    """A turn that ends when ``finish`` is set; its Stop records itself and ends it."""

    async def produce() -> None:
        await finish.wait()

    task = asyncio.create_task(produce())

    def stop() -> None:
        stops.append(name)
        finish.set()

    finalize_registry.register_inflight_stream(uuid4(), task, stop=stop)
    return task


@pytest.mark.asyncio
async def test_a_turn_that_finishes_in_the_window_is_never_stopped() -> None:
    finish, stops = asyncio.Event(), list[str]()
    turn = _turn(finish, stops, "quick")
    drain = asyncio.create_task(
        shutdown_drain.drain_inflight_streams(finish_seconds=5, save_seconds=1)
    )
    await asyncio.sleep(0.01)
    assert not drain.done()
    finish.set()
    await asyncio.wait_for(drain, timeout=1)
    assert turn.done() and stops == []


@pytest.mark.asyncio
async def test_a_turn_still_running_at_the_deadline_is_stopped_and_its_save_awaited() -> None:
    quick_finish, slow_finish, stops = asyncio.Event(), asyncio.Event(), list[str]()
    quick = _turn(quick_finish, stops, "quick")
    slow = _turn(slow_finish, stops, "slow")
    quick_finish.set()

    await asyncio.wait_for(
        shutdown_drain.drain_inflight_streams(finish_seconds=0.05, save_seconds=1), timeout=2
    )

    assert stops == ["slow"]
    assert quick.done() and slow.done()


@pytest.mark.asyncio
async def test_a_save_that_outlasts_the_drain_is_left_to_the_lifespan() -> None:
    """The drain never waits past ``save_seconds``: uvicorn's 30 s wait must not run out."""
    stops: list[str] = []

    async def never_saves() -> None:
        await asyncio.Event().wait()

    stuck = asyncio.create_task(never_saves())
    finalize_registry.register_inflight_stream(uuid4(), stuck, stop=lambda: stops.append("stuck"))
    await asyncio.wait_for(
        shutdown_drain.drain_inflight_streams(finish_seconds=0.01, save_seconds=0.01), timeout=1
    )
    assert stops == ["stuck"] and not stuck.done()
    stuck.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await stuck


@pytest.mark.asyncio
async def test_the_signal_starts_one_drain_and_the_lifespan_waits_for_it() -> None:
    finish, stops = asyncio.Event(), list[str]()
    turn = _turn(finish, stops, "turn")

    shutdown_drain.begin_stream_drain()
    first = shutdown_drain._drain
    shutdown_drain.begin_stream_drain()
    assert shutdown_drain._drain is first is not None

    waiter = asyncio.create_task(shutdown_drain.wait_for_stream_drain())
    await asyncio.sleep(0.01)
    assert not waiter.done()
    finish.set()
    await asyncio.wait_for(waiter, timeout=1)
    assert turn.done() and stops == []


@pytest.mark.asyncio
async def test_with_no_turn_running_the_drain_ends_at_once() -> None:
    shutdown_drain.begin_stream_drain()
    await asyncio.wait_for(shutdown_drain.wait_for_stream_drain(), timeout=0.5)
