"""A budget on the synchronous work a coroutine does on the event loop (``core/loop_budget``).

A pattern whose search grows with the square of its text is stopped where it stands, inside
the call or the coroutine step that ran it, and nowhere else: the loop goes on.
"""

from __future__ import annotations

import asyncio
import contextlib
import gc
import hashlib
import re
import signal
import sys
import threading
import time
import weakref
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from app.core import loop_budget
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


# Finalizers: the C code that runs one swallows what it raises, so a stop raised there is lost,
# leaves the finalizer half done (a socket never closed) and is reported as "unraisable".

_FINALIZER_SECONDS = 0.0004
# Each step ends by itself after this long: a stop lost in a finalizer fails, never hangs.
_LONG = 2.0


def _spin(seconds: float) -> None:
    end = time.thread_time() + seconds
    while time.thread_time() < end:
        pass


class _Tally:
    def __init__(self) -> None:
        self.started = 0
        self.finished = 0

    def run(self, *_args: object) -> None:
        self.started += 1
        _spin(_FINALIZER_SECONDS)
        self.finished += 1


@pytest.fixture
def unraisable() -> Iterator[list[object]]:
    """What reaches ``sys.unraisablehook``, the budget's own hook left out of the way: so the
    stop must never be raised in a finalizer, not merely be kept from the report."""
    run_bounded(sum, [1], budget=_budget())  # the budget's hooks are installed before ours
    reported: list[object] = []
    hook = sys.unraisablehook
    sys.unraisablehook = reported.append
    try:
        yield reported
    finally:
        sys.unraisablehook = hook


def _stopped_soon(step: Callable[[], None]) -> None:
    budget = LoopBudget(step=_STEP, total=10.0, floor=0.0)
    start = time.thread_time()
    with pytest.raises(LoopBudgetExceeded):
        run_bounded(step, budget=budget)
    assert time.thread_time() - start < _STEP + 0.1


def test_a_finalizer_runs_to_its_end_and_the_step_is_still_stopped(
    unraisable: list[object],
) -> None:
    """Most of the step is spent in a ``__del__``, a weakref callback and a
    ``weakref.finalize``, each run as an object is dropped: none is cut short."""
    tally = _Tally()

    class Held:
        def __del__(self) -> None:
            tally.run()

    def dropping() -> None:
        end = time.thread_time() + _LONG
        while time.thread_time() < end:
            Held()
            weakref.ref(kept := Held(), tally.run)
            weakref.finalize(kept, tally.run)
            del kept
            _spin(_FINALIZER_SECONDS / 4)

    for _ in range(3):
        _stopped_soon(dropping)
    assert tally.started == tally.finished > 0
    assert unraisable == []


def test_a_collection_heavy_step_is_stopped_outside_the_collector(
    unraisable: list[object],
) -> None:
    """Cycles with a ``__del__``, and generators in a cycle whose ``finally`` does the work
    (a finalizer no frame names: only the collector's own mark finds it), collected again and
    again under another ``gc.callbacks`` entry that runs after the budget's at "stop": the
    collector's work is never cut."""
    tally = _Tally()
    closed = _Tally()

    def held(box: list[object]) -> Iterator[None]:
        try:
            yield
        finally:
            closed.run()

    class Cycle:
        def __init__(self) -> None:
            self.me = self

        def __del__(self) -> None:
            tally.run()

    def collecting() -> None:
        end = time.thread_time() + _LONG
        while time.thread_time() < end:
            for _ in range(3):
                Cycle()
                box: list[object] = []
                generator = held(box)
                next(generator)
                box.append(generator)
                del generator, box
            gc.collect(0)

    gc.callbacks.append(tally.run)
    try:
        for _ in range(3):
            _stopped_soon(collecting)
    finally:
        gc.callbacks.remove(tally.run)
    assert tally.started == tally.finished > 0
    assert closed.started == closed.finished > 0
    assert unraisable == []


def test_a_stop_a_finalizer_swallowed_is_kept_from_the_hook_and_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A finalizer no frame names (a generator closed as it is dropped) may still swallow the
    stop: it never reaches the hook before the budget's, and the step is stopped after it."""
    run_bounded(sum, [1], budget=_budget())
    reported: list[object] = []
    monkeypatch.setattr(loop_budget, "_previous_hook", reported.append, raising=False)
    closed = _Tally()

    def held() -> Iterator[None]:
        try:
            yield
        finally:
            closed.run()

    def dropping() -> None:
        end = time.thread_time() + _LONG
        while time.thread_time() < end:
            next(held())

    for _ in range(3):
        _stopped_soon(dropping)
    assert reported == []


def test_any_other_unraisable_still_reaches_the_hook(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the budget's own stop is kept from the hook: a ``__del__`` that fails while a step
    runs is reported as ever (to Sentry, to pytest)."""
    run_bounded(sum, [1], budget=_budget())
    reported: list[Any] = []
    monkeypatch.setattr(loop_budget, "_previous_hook", reported.append)

    class Broken:
        def __del__(self) -> None:
            raise ValueError("a finalizer's own error")

    def dropping() -> None:
        Broken()

    run_bounded(dropping, budget=_budget())
    assert [type(item.exc_value) for item in reported] == [ValueError]
