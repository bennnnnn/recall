"""A budget on the synchronous work a coroutine does on the event loop (``core/loop_budget``).

A pattern whose search grows with the square of its text is stopped where it stands, inside
the call or the coroutine step that ran it, and nowhere else: the loop goes on.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import re
import signal
import threading
import time
from typing import Any

import pytest

from app.core.loop_budget import (
    LoopBudget,
    LoopBudgetExceeded,
    bounded,
    budget_for,
    run_bounded,
    within_budget,
)

# They assert on the wall clock, so CI runs them alone (``test_wall_clock_marks``).
pytestmark = pytest.mark.wall_clock

# Quadratic: about 30 s on this run, far past every budget here.
_SLOW = re.compile(r"\s+$")
_RUN = " " * 200_000 + "x"
_STEP = 0.1


def _budget(step: float = _STEP, total: float = 10.0) -> LoopBudget:
    return LoopBudget(step=step, total=total)


def test_a_slow_call_is_stopped_inside_it() -> None:
    budget = _budget()
    start = time.perf_counter()
    with pytest.raises(LoopBudgetExceeded):
        run_bounded(lambda: _SLOW.search(_RUN), budget=budget)
    assert time.perf_counter() - start < 1.0
    assert budget.spent >= _STEP


def test_a_broad_except_cannot_keep_the_call_going() -> None:
    def swallowing() -> None:
        # The point: it swallows the first stop, and goes on to more of the same work.
        with contextlib.suppress(Exception):
            _SLOW.search(_RUN)
        _SLOW.search(_RUN)

    start = time.perf_counter()
    with pytest.raises(LoopBudgetExceeded):
        run_bounded(swallowing, budget=_budget())
    assert time.perf_counter() - start < 1.0


def test_a_fast_call_returns_its_value_and_leaves_no_alarm() -> None:
    assert run_bounded(sum, [1, 2, 3], budget=_budget()) == 6
    assert signal.getitimer(signal.ITIMER_PROF) == (0.0, 0.0)
    # After the call the same work runs to its end, unstopped.
    assert _SLOW.search(" " * 3_000 + "x") is None


def test_each_step_of_a_coroutine_is_held_to_the_budget_and_the_loop_goes_on() -> None:
    async def slow_step() -> str:
        await asyncio.sleep(0.01)
        _SLOW.search(_RUN)
        return "done"

    async def main() -> float:
        gaps: list[float] = []

        async def heartbeat() -> None:
            last = time.perf_counter()
            while True:
                await asyncio.sleep(0.005)
                now = time.perf_counter()
                gaps.append(now - last)
                last = now

        beat = asyncio.create_task(heartbeat())
        await asyncio.sleep(0.02)
        with pytest.raises(LoopBudgetExceeded):
            await bounded(slow_step(), budget=_budget())
        await asyncio.sleep(0.02)  # the heartbeat records the gap the step left
        beat.cancel()
        return max(gaps)

    assert asyncio.run(main()) < 0.6


def test_a_coroutine_returns_and_a_cancel_reaches_it() -> None:
    async def answer() -> int:
        await asyncio.sleep(0)
        return 42

    async def main() -> tuple[int, bool]:
        value = await bounded(answer(), budget=_budget())
        task = asyncio.ensure_future(bounded(asyncio.sleep(10), budget=_budget()))
        await asyncio.sleep(0.01)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            return value, True
        return value, False

    assert asyncio.run(main()) == (42, True)


def test_off_the_main_thread_the_work_runs_unbounded() -> None:
    """A run far past its step, with no floor: armed, it would stop at once (review of #3066:
    the old run was under the floor and passed either way)."""
    budget = LoopBudget(step=0.0001, total=0.0001, floor=0.0)
    found: list[object] = []
    start = time.perf_counter()
    worker = threading.Thread(
        target=lambda: found.append(
            run_bounded(lambda: _SLOW.search(" " * 20_000 + "x"), budget=budget)
        )
    )
    worker.start()
    worker.join()
    assert found == [None]
    assert time.perf_counter() - start > 0.05  # it ran far past its step: never stopped


def test_another_threads_work_never_cuts_a_step_short() -> None:
    """The alarm counts the whole process's CPU; the stop counts the loop thread's own. A
    thread hashing (the GIL released) while the loop's step runs takes nothing from it."""
    stop = threading.Event()

    def hashing() -> None:
        block = b"x" * 50_000_000
        while not stop.is_set():
            hashlib.sha256(block).digest()

    def busy() -> int:
        end = time.thread_time() + 0.2
        turns = 0
        while time.thread_time() < end:
            turns += 1
        return turns

    # Two hashing threads: the process spends about twice the loop thread's CPU or more.
    workers = [threading.Thread(target=hashing) for _ in range(2)]
    for worker in workers:
        worker.start()
    try:
        time.sleep(0.05)
        assert run_bounded(busy, budget=LoopBudget(step=0.3, total=10.0)) > 0
    finally:
        stop.set()
        for worker in workers:
            worker.join()


def test_a_coroutine_sees_its_own_stop() -> None:
    """The stop is raised in the coroutine's frames, so its own handler sees it and the step
    ends as the coroutine says."""

    async def careful() -> str:
        await asyncio.sleep(0)
        try:
            _SLOW.search(_RUN)
        except LoopBudgetExceeded:
            return "stopped, and said so"
        return "ran"

    assert asyncio.run(bounded_main(careful())) == "stopped, and said so"


async def bounded_main(work: Any) -> Any:
    return await bounded(work, budget=_budget())


def test_a_task_started_under_a_budget_is_held_to_it() -> None:
    async def slow() -> None:
        await asyncio.sleep(0)
        _SLOW.search(_RUN)

    async def short() -> str:
        await asyncio.sleep(0)
        return "unbounded" if _SLOW.search(" " * 2_000 + "x") is None else "matched"

    async def main() -> tuple[bool, str]:
        with budget_for(_budget()):
            task = asyncio.create_task(within_budget(slow()))
            try:
                await task
                held = False
            except LoopBudgetExceeded:
                held = True
        # Outside a budget, the same wrapper adds nothing.
        return held, await within_budget(short())

    assert asyncio.run(main()) == (True, "unbounded")


def test_past_its_total_each_step_gets_only_the_floor() -> None:
    budget = LoopBudget(step=1.0, total=2.0, floor=0.05)
    assert budget.next_step() == 1.0
    budget.spent = 1.5
    assert budget.next_step() == 0.5
    budget.spent = 3.0
    assert budget.next_step() == 0.05
