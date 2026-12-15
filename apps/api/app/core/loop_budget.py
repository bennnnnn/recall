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

The alarm is ``ITIMER_PROF`` (signal ``SIGPROF``): nothing else in the API uses it, while
``SIGALRM`` is pytest-timeout's. It counts the whole process's CPU, other threads' too, so it
only wakes the handler: the stop is decided on the loop thread's own CPU time
(``time.thread_time``), and work in another thread never cuts a step short. It is armed on
the main thread only, where uvicorn runs the loop (each worker process its own), and only
when ``SIGPROF`` is unused or ours and no profiling timer runs; otherwise the work runs
unbounded. A timer is not inherited by a forked child, and the SymPy pool's workers are
spawned fresh, so the pool never sees it. ``fn`` is Python code (a pass, a coroutine's
``send``): the stop is raised in the frames ``fn`` runs, never in the bookkeeping around it,
so a step that has returned keeps its result and a coroutine always sees its own stop.

A finalizer is never stopped: a ``__del__``, a weakref callback, a ``gc.callbacks`` entry, or
anything the collector runs (``core/finalizers``). The C code that calls one swallows what it
raises as "unraisable": a stop raised there would be lost, leave the finalizer half done (a
socket never closed) and reach ``sys.unraisablehook``. Found in one, the stop waits for the
work's own frames: it is raised at the next line or jump they run (``sys.monitoring``), with
the alarm back in ``_RETRY`` seconds besides. A stop a finalizer no frame names swallowed (a
generator closed as it is dropped) is kept from the hook and waits the same way.

``within_budget(awaitable)`` holds a task a pass starts (a status-announced step, a quiz
card's verdict) to the budget of the work that started it (``budget_for``), so the work a
pass hands to another task is held too.
"""

from __future__ import annotations

import logging
import signal
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Generator, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from types import CodeType, FrameType
from typing import Any

from app.core import finalizers

logger = logging.getLogger(__name__)

# How often the alarm raises again past the budget, while the bounded call still runs.
_REPEAT = 0.02
# How soon the alarm comes back after it found a finalizer running, where it could not stop.
_RETRY = 0.002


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
# The ``sys.monitoring`` tool that raises a stop a finalizer held off (None: none was free),
# and the code it watches for a line or a jump.
_MONITOR = sys.monitoring
_TOOLS = (4, 3)
_WATCHED = _MONITOR.events.LINE | _MONITOR.events.JUMP
_tool: int | None = None
_watching: set[CodeType] = set()


def _on_alarm(signum: int, frame: FrameType | None) -> None:
    guard = _guard
    # In run_bounded's or _call's own frame (arming, disarming, a step just returned) the
    # alarm never raises: only in the frames the bounded work runs.
    if guard is None or not guard.active or frame is None or frame is guard.frame:
        return
    if frame.f_code is _call.__code__ or time.thread_time() < guard.deadline:
        return
    _stop(frame, guard)


def _stop(frame: FrameType, guard: _Guard) -> None:
    """Raises the stop in ``frame`` when no finalizer runs between it and the guard's;
    otherwise has it raised where the work resumes."""
    where = finalizers.place(frame, guard.frame, hooks=(_previous_hook, _on_unraisable), skip=_SKIP)
    if where is None:
        return
    if where.safe:
        _unwatch()
        raise LoopBudgetExceeded("synchronous work held the event loop past its budget")
    _resume_at(where.resumers)


def _resume_at(codes: tuple[CodeType, ...]) -> None:
    """The stop is raised at the next line or jump ``codes`` run, and the alarm comes back."""
    if _TIMER is not None:
        signal.setitimer(_TIMER, _RETRY, _REPEAT)
    if _tool is None:
        return
    for code in codes:
        if code not in _watching:
            _MONITOR.set_local_events(_tool, code, _WATCHED)
            _watching.add(code)


def _unwatch() -> None:
    if _tool is not None:
        for code in _watching:
            _MONITOR.set_local_events(_tool, code, 0)
    _watching.clear()


def _on_event(_code: CodeType, *_where: int) -> None:
    """A line or a jump in watched code: the stop, when its frame is the work's own."""
    guard = _guard
    if guard is None or not guard.active or time.thread_time() < guard.deadline:
        return
    _stop(sys._getframe(1), guard)


def _on_unraisable(unraisable: Any) -> None:
    """A stop a finalizer swallowed while its step runs waits for the work's own frames;
    anything else goes on to the hook that was there before."""
    trace = unraisable.exc_traceback
    while trace is not None and trace.tb_next is not None:
        trace = trace.tb_next
    guard = _guard
    ours = trace is not None and trace.tb_frame.f_code is _stop.__code__
    if not ours or guard is None or not guard.active:
        _previous_hook(unraisable)
        return
    where = finalizers.place(
        sys._getframe(1), guard.frame, hooks=(_previous_hook, _on_unraisable), skip=_SKIP
    )
    _resume_at(where.resumers if where is not None else ())


_previous_hook = sys.unraisablehook


def _install() -> None:
    """The alarm's handler, the collector's callback, the monitoring tool and the unraisable
    hook, once and for good: harmless while no step is bounded."""
    global _previous_hook, _tool
    if _SIGNAL is None:
        return
    # Never put back: a SIGPROF still pending after the timer stops would end the process
    # under the default action.
    signal.signal(_SIGNAL, _on_alarm)
    # A system call another thread is in when it arrives restarts, never fails.
    signal.siginterrupt(_SIGNAL, False)
    finalizers.install()
    for tool in _TOOLS:
        if _tool is None and _MONITOR.get_tool(tool) is None:
            _MONITOR.use_tool_id(tool, "loop_budget")
            _MONITOR.register_callback(tool, _MONITOR.events.LINE, _on_event)
            _MONITOR.register_callback(tool, _MONITOR.events.JUMP, _on_event)
            _tool = tool
    if sys.unraisablehook is not _on_unraisable:
        _previous_hook = sys.unraisablehook
        sys.unraisablehook = _on_unraisable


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
    if signal.getsignal(_SIGNAL) is not _on_alarm:
        _install()
    started = time.perf_counter()
    _guard = _Guard(frame=sys._getframe(), deadline=time.thread_time() + seconds)
    signal.setitimer(_TIMER, seconds, _REPEAT)
    try:
        return _call(fn, args)
    finally:
        _guard.active = False
        signal.setitimer(_TIMER, 0.0)
        _unwatch()
        _guard = None
        budget.spent += time.perf_counter() - started


def _call[T](fn: Callable[..., T], args: tuple[Any, ...]) -> T:
    """``fn(*args)`` one frame below ``run_bounded``'s: the alarm raises in the frames ``fn``
    runs, never in this one or ``run_bounded``'s."""
    return fn(*args)


# The stop is never raised in ``_call`` (the unraisable hooks run as a finalizer does).
_SKIP = frozenset({_call.__code__})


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


_CURRENT: ContextVar[LoopBudget | None] = ContextVar("loop_budget", default=None)


@contextmanager
def budget_for(budget: LoopBudget) -> Iterator[None]:
    """Within it, ``within_budget`` holds the tasks started here (and they inherit it) to
    ``budget``."""
    token = _CURRENT.set(budget)
    try:
        yield
    finally:
        _CURRENT.reset(token)


async def within_budget[T](awaitable: Awaitable[T]) -> T:
    """``awaitable``, each of its steps held to the budget of the work that started it, when
    there is one (``budget_for``)."""
    budget = _CURRENT.get()
    return await (awaitable if budget is None else bounded(awaitable, budget=budget))
