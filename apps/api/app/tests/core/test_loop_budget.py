"""A budget on the synchronous work a coroutine does on the event loop (``core/loop_budget``).

A pattern whose search grows with the square of its text is stopped where it stands, inside
the call or the coroutine step that ran it, and nowhere else: the loop goes on.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import signal
import threading
import time

import pytest

from app.core.loop_budget import LoopBudget, LoopBudgetExceeded, bounded, run_bounded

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
        run_bounded(_SLOW.search, _RUN, budget=budget)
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
    found: list[object] = []
    worker = threading.Thread(
        target=lambda: found.append(
            run_bounded(_SLOW.search, " " * 2_000 + "x", budget=_budget(step=0.0001))
        )
    )
    worker.start()
    worker.join()
    assert found == [None]


def test_past_its_total_each_step_gets_only_the_floor() -> None:
    budget = LoopBudget(step=1.0, total=2.0, floor=0.05)
    assert budget.next_step() == 1.0
    budget.spent = 1.5
    assert budget.next_step() == 0.5
    budget.spent = 3.0
    assert budget.next_step() == 0.05
