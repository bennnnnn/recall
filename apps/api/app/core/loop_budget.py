"""A budget on the synchronous work a coroutine does on the event loop.

Python's ``re`` matches in C with the GIL held. A pattern whose search time grows with the
square of its input held the API's event loop, and every socket and request on the machine
with it, for seconds on one long reply (the regex scan of 2026-12-14: 162 patterns, up to
80 s on a 32k-character text). A thread would not free the loop, since the match keeps the
GIL, and a worker process cannot take a turn's finalize state. But the matcher checks for
signals every few thousand steps, so a signal handler that raises stops it where it stands.

``run_bounded(fn, *args, budget=)`` calls ``fn`` with a CPU-time alarm armed: past the
budget's step it raises ``LoopBudgetExceeded`` (a ``TimeoutError``) inside ``fn``, again
every ``_REPEAT`` seconds while ``fn`` goes on (a broad ``except`` in it cannot keep the
loop), and never outside ``fn``'s own frames. ``bounded(awaitable, budget=)`` gives each step
of a coroutine, the code it runs between two awaits, the same allowance. ``LoopBudget``
holds what one piece of work may take: each step at most ``step`` seconds, all steps
together about ``total``, and once that is spent each step only ``floor``, so a hostile text
costs a bounded time however many passes read it.

The alarm is ``ITIMER_PROF`` (process CPU time, signal ``SIGPROF``): nothing else in the
API uses it, while ``SIGALRM`` is pytest-timeout's. It works on the main thread only, where
uvicorn runs the loop; elsewhere, or when another handler already owns ``SIGPROF``, the
work runs unbounded.
"""

from __future__ import annotations

import logging
import signal
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Generator
from dataclasses import dataclass
from types import FrameType
from typing import Any

logger = logging.getLogger(__name__)

# How often the alarm raises again past the budget, while the bounded call still runs.
_REPEAT = 0.02


class LoopBudgetExceeded(TimeoutError):
    """Synchronous work on the event loop ran past its budget."""


@dataclass
class LoopBudget:
    """What one piece of work (a reply's finalize) may hold the loop for.

    ``step``: the most one call or coroutine step runs. ``total``: the most all of them run
    together before each is cut to ``floor``. ``spent``: what they have run so far.
    """

    step: float
    total: float
    floor: float = 0.05
    spent: float = 0.0

    def next_step(self) -> float:
        """The allowance of the next step."""
        return max(self.floor, min(self.step, self.total - self.spent))


@dataclass
class _Guard:
    # The frame of the ``run_bounded`` call: the alarm raises only in frames it called.
    frame: FrameType
    deadline: float
    active: bool = True


_guard: _Guard | None = None
_SIGNAL = getattr(signal, "SIGPROF", None)
_TIMER = getattr(signal, "ITIMER_PROF", None)


def _on_alarm(signum: int, frame: FrameType | None) -> None:
    guard = _guard
    # In run_bounded's own frame (arming, disarming) the alarm never raises.
    if guard is None or not guard.active or frame is None or frame is guard.frame:
        return
    if time.process_time() < guard.deadline:
        return
    current: FrameType | None = frame.f_back
    while current is not None:
        if current is guard.frame:
            raise LoopBudgetExceeded("synchronous work held the event loop past its budget")
        current = current.f_back


def _can_arm() -> bool:
    """The alarm can be armed here: the main thread, ``SIGPROF`` ours or unused, no timer."""
    if _SIGNAL is None or _TIMER is None or _guard is not None:
        return False
    if threading.current_thread() is not threading.main_thread():
        return False
    handler = signal.getsignal(_SIGNAL)
    if handler not in (_on_alarm, signal.SIG_DFL, signal.SIG_IGN, None):
        return False
    return signal.getitimer(_TIMER) == (0.0, 0.0)


def run_bounded[T](fn: Callable[..., T], *args: Any, budget: LoopBudget) -> T:
    """``fn(*args)``, raising ``LoopBudgetExceeded`` inside it past the budget's next step.

    A call inside another bounded call runs under the outer one's alarm.
    """
    global _guard
    if _SIGNAL is None or _TIMER is None or not _can_arm():
        return fn(*args)
    seconds = budget.next_step()
    # Installed for good, never put back: a SIGPROF still pending after the timer stops would
    # end the process under the default action.
    if signal.getsignal(_SIGNAL) is not _on_alarm:
        signal.signal(_SIGNAL, _on_alarm)
        # A system call another thread is in when it arrives restarts, never fails.
        signal.siginterrupt(_SIGNAL, False)
    started = time.perf_counter()
    _guard = _Guard(frame=sys._getframe(), deadline=time.process_time() + seconds)
    signal.setitimer(_TIMER, seconds, _REPEAT)
    try:
        return _call(fn, args)
    finally:
        _guard.active = False
        signal.setitimer(_TIMER, 0.0)
        _guard = None
        budget.spent += time.perf_counter() - started


def _call[T](fn: Callable[..., T], args: tuple[Any, ...]) -> T:
    """``fn(*args)`` one frame below ``run_bounded``'s: the alarm raises in this frame and
    those it calls, never in ``run_bounded``'s own bookkeeping, even when ``fn`` is C code."""
    return fn(*args)


class _Steps[T](Generator[Any, Any, T]):
    """The steps of an awaitable, each sent or thrown under ``run_bounded``: what ``await``
    drives in its place (a value sent in, a cancel thrown in, a close)."""

    def __init__(self, steps: Generator[Any, Any, T], budget: LoopBudget) -> None:
        self._steps = steps
        self._budget = budget

    def send(self, value: Any) -> Any:
        return run_bounded(self._steps.send, value, budget=self._budget)

    def throw(self, error: Any, *_legacy: Any) -> Any:
        return run_bounded(self._steps.throw, error, budget=self._budget)

    def close(self) -> None:
        self._steps.close()


class _Bounded[T]:
    """An awaitable that runs each step of ``awaitable`` under ``run_bounded``."""

    def __init__(self, awaitable: Awaitable[T], budget: LoopBudget) -> None:
        self._awaitable = awaitable
        self._budget = budget

    def __await__(self) -> Generator[Any, Any, T]:
        return _Steps(self._awaitable.__await__(), self._budget)


def bounded[T](awaitable: Awaitable[T], *, budget: LoopBudget) -> Awaitable[T]:
    """``awaitable`` with each of its steps held to the budget (``run_bounded``)."""
    return _Bounded(awaitable, budget)
