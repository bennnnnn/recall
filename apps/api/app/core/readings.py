"""Readings: pure reads of a message, done off the event loop and kept for the turn.

Subject detection and the maths, physics and chemistry readers are pure functions of
the text, CPU-bound, and unbounded on a hostile message: maths parses with SymPy, and
physics and chemistry run hundreds of patterns. On the event loop one such message
stalled every request on the machine for minutes (code-health audit SCALE-01).

A function marked ``@reading`` keeps its result for the current turn.
``await read_off_loop(fn, ...)`` runs ``fn`` in the killable SymPy pool, records every
reading made there, and the turn replays them, so the sync callers deep in prompt
building get their answer without reading on the loop. A pool read that times out
declines the turn's readings: each then returns its ``declined`` value (no subject, no
intent), and the model answers without a verified solve.

Inside a turn whose message was read, a reading that was not (another text, another
argument) is computed on the event loop: it still runs, and logs, and the test suite
fails on it (``app/tests/loop_guard.py``, which also fails on SymPy run on the loop).
"""

from __future__ import annotations

import asyncio
import copy
import functools
import inspect
import logging
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from types import FrameType
from typing import Any, cast

logger = logging.getLogger(__name__)

# The turn's readings, by (reading name, bound arguments). ``_DECLINED`` marks a turn whose
# pool read gave up: every reading then returns its declined value.
_DECLINED = ("__declined__",)
# What a turn keeps beside its readings (``keep_for_turn``): the turn's own objects (its
# live read is a running task), never sent to a pool worker, which could not take them.
_TURN = "__turn__"
_MEMO: ContextVar[dict[tuple[Any, ...], Any] | None] = ContextVar("readings", default=None)
# Set by ``reads_aside``: the reads within it never decline the turn.
_ASIDE: ContextVar[bool] = ContextVar("reads_aside", default=False)
_IMMUTABLE = (str, int, float, bool, bytes, type(None), frozenset)
_COROUTINE_FLAGS = inspect.CO_COROUTINE | inspect.CO_ASYNC_GENERATOR
# Production logs a reading on the loop at most once per reading in this window.
_LOG_EVERY_SECONDS = 300.0
_last_logged: dict[str, float] = {}
# Called with the reading's name and the async function running it on the loop (tests).
on_loop_hooks: list[Callable[[str, str], None]] = []


@contextmanager
def reads_aside() -> Iterator[None]:
    """Within it, every ``read_off_loop`` is a ``read_aside``: a read the turn can do
    without (one part of a message, whichever subject reads it), whose pool giving up
    returns its None and never declines the turn's other readings."""
    token = _ASIDE.set(True)
    try:
        yield
    finally:
        _ASIDE.reset(token)


def begin_turn() -> None:
    """Start an empty set of readings for the turn running in this context.

    Tasks the turn starts afterwards share it; the next turn starts its own.
    """
    _MEMO.set({})


def reading[F: Callable[..., Any]](*, declined: Any = None) -> Callable[[F], F]:
    """Keep this pure reader's results for the turn; ``declined`` is its no-answer value.

    ``declined`` may be a callable taking the reader's arguments. The reading keeps the
    reader's type, and an ``lru_cache`` under it keeps ``cache_clear``.
    """

    def wrap(fn: F) -> F:
        name = f"{fn.__module__}.{fn.__qualname__}"
        signature = inspect.signature(fn)

        @functools.wraps(fn)
        def read(*args: Any, **kwargs: Any) -> Any:
            memo = _MEMO.get()
            key = _key(name, signature, args, kwargs)
            if memo is not None and key is not None:
                if key in memo:
                    return _fresh(memo[key])
                if _DECLINED in memo:
                    value = declined(*args, **kwargs) if callable(declined) else declined
                    return _fresh(value)
            if memo is not None:
                _note_if_on_loop(name)
            result = fn(*args, **kwargs)
            if memo is not None and key is not None:
                memo[key] = result
            return _fresh(result)

        # An lru_cache under the reading keeps its controls (tests clear it).
        for control in ("cache_clear", "cache_info"):
            if hasattr(fn, control):
                setattr(read, control, getattr(fn, control))
        # A function takes attributes; mypy models none.
        read._reading_key = lambda *args, **kwargs: _key(name, signature, args, kwargs)  # type: ignore[attr-defined]
        return cast(F, read)

    return wrap


def kept_per_turn[F: Callable[..., Any]](fn: F) -> F:
    """Keep this pure reader's answers for the turn, by its arguments: one asked again and
    again while a turn is built and finalized, on the loop and off it.

    Not a ``reading``: it may run on the event loop (it is cheap on a short message), and a
    declined pool read does not decline it. Its answers ride back from the pool with the
    turn's readings. ``writing_request_kind`` ran 12 times and ``is_chart_question`` 6
    times on one turn, 262 ms of the loop on a 32 KB message (PERF-02, 2026-11-13). Outside
    a turn it computes each time."""
    name = f"{fn.__module__}.{fn.__qualname__}"
    signature = inspect.signature(fn)

    @functools.wraps(fn)
    def read(*args: Any, **kwargs: Any) -> Any:
        memo = _MEMO.get()
        key = _key(name, signature, args, kwargs) if memo is not None else None
        if memo is None or key is None:
            return fn(*args, **kwargs)
        kept_key = ("__kept__", *key)
        if kept_key not in memo:
            memo[kept_key] = fn(*args, **kwargs)
        return _fresh(memo[kept_key])

    # A function takes attributes; mypy models none.
    read._kept_key = lambda *args, **kwargs: _key(name, signature, args, kwargs)  # type: ignore[attr-defined]
    return cast(F, read)


def kept_answer[T](fn: Callable[..., T], *args: Any, **kwargs: Any) -> T | None:
    """The turn's kept answer of the ``kept_per_turn`` reader ``fn`` at these arguments, or
    None when the turn has not asked it. Never computes one."""
    memo = _MEMO.get()
    keyer = getattr(fn, "_kept_key", None)
    if memo is None or keyer is None:
        return None
    key = keyer(*args, **kwargs)
    if key is None or ("__kept__", *key) not in memo:
        return None
    kept: T = memo[("__kept__", *key)]
    return _fresh(kept)


async def read_aside[T](
    fn: Callable[..., T],
    *args: Any,
    timeout: float,  # noqa: ASYNC109 - the pool implements it
    **kwargs: Any,
) -> T | None:
    """``read_off_loop`` for a read the turn can do without (``chat.decision.posed_read``'s look at
    the reply before it): a pool that gives up returns None and the turn's readings stay
    as they were, never declined, so its own solve still reads its message."""
    from app.core.sympy_executor import run_sympy

    memo = _MEMO.get()
    if memo is None:
        memo = {}
        _MEMO.set(memo)
    if _DECLINED in memo:
        return None
    keyer = getattr(fn, "_reading_key", None)
    key = keyer(*args, **kwargs) if keyer is not None else None
    if key is not None and key in memo:
        kept: T = memo[key]
        return _fresh(kept)
    try:
        result: T
        result, recorded = await run_sympy(
            _record, fn, args, kwargs, _pool_seed(memo), timeout=timeout, lane="reading"
        )
    except Exception as exc:
        logger.info(
            "reading %s set aside (%s)", getattr(fn, "__qualname__", fn), type(exc).__name__
        )
        return None
    memo.update(recorded)
    return result


async def run_with_readings[T](
    fn: Callable[..., T],
    *args: Any,
    timeout: float,  # noqa: ASYNC109 - the pool implements it
) -> T:
    """``run_sympy(fn, *args)`` for a solve, with the turn's readings: what the turn already
    read (routing solved the line's physics) is not worked out again in the worker, and what
    the worker reads is kept. It raises as ``run_sympy`` does. Outside a turn, or on a turn
    whose readings were declined, it runs as a plain solve: a declined value is for the
    turn's own reads, never a solve's."""
    from app.core.sympy_executor import run_sympy

    memo = _MEMO.get()
    if memo is None or _DECLINED in memo:
        return await run_sympy(fn, *args, timeout=timeout)
    result: T
    result, recorded = await run_sympy(_record, fn, args, {}, _pool_seed(memo), timeout=timeout)
    memo.update(recorded)
    return result


def _pool_seed(memo: dict[tuple[Any, ...], Any]) -> dict[tuple[Any, ...], Any]:
    """The readings so far, for the worker; what the turn keeps for itself stays here: one
    unpicklable kept value (the live read's task) failed every turn's read (2026-11-21)."""
    return {key: value for key, value in memo.items() if not (key and key[0] == _TURN)}


def kept_reading[T](fn: Callable[..., T], *args: Any, **kwargs: Any) -> T | None:
    """The turn's kept reading of ``fn`` at these arguments, or None when it was not read.

    Never computes one: for code that may use a reading only when the pool made it (a
    money follow-up's earlier lines, ``turn_prep.money``). Outside a turn it is None.
    """
    memo = _MEMO.get()
    keyer = getattr(fn, "_reading_key", None)
    if memo is None or keyer is None:
        return None
    key = keyer(*args, **kwargs)
    if key is None or key not in memo:
        return None
    kept: T = memo[key]
    return _fresh(kept)


async def read_off_loop[T](
    fn: Callable[..., T],
    *args: Any,
    timeout: float,  # noqa: ASYNC109 - the pool implements it
    **kwargs: Any,
) -> T | None:
    """``fn(*args, **kwargs)`` in the SymPy pool, its readings kept for this turn.

    None when the pool gave up (a timeout, no free slot, or an error): the turn's
    readings are then declined, so nothing reads the message on the loop afterwards.
    """
    from app.core.sympy_executor import run_sympy

    if _ASIDE.get():
        return await read_aside(fn, *args, timeout=timeout, **kwargs)
    memo = _MEMO.get()
    if memo is None:
        memo = {}
        _MEMO.set(memo)
    if _DECLINED in memo:
        return None
    keyer = getattr(fn, "_reading_key", None)
    key = keyer(*args, **kwargs) if keyer is not None else None
    if key is not None and key in memo:
        kept: T = memo[key]
        return _fresh(kept)
    try:
        result: T
        result, recorded = await run_sympy(
            _record, fn, args, kwargs, _pool_seed(memo), timeout=timeout, lane="reading"
        )
    except Exception as exc:
        logger.warning(
            "reading %s gave up (%s); this turn reads no subject",
            getattr(fn, "__qualname__", fn),
            type(exc).__name__,
        )
        memo[_DECLINED] = True
        return None
    memo.update(recorded)
    return result


def keep_for_turn(name: str, value: Any) -> None:
    """Keep one thing the turn decided, beside its readings: what this turn's message is,
    not a reading of an argument, so its callers ask for it by name, not by text."""
    memo = _MEMO.get()
    if memo is not None:
        memo[(_TURN, name)] = value


def kept_for_turn(name: str) -> Any:
    """What ``keep_for_turn`` kept as ``name`` this turn, or None (no turn, nothing kept)."""
    memo = _MEMO.get()
    return None if memo is None else memo.get((_TURN, name))


# The turn's read of the message (chat's ``TurnDecision`` task), kept under this one name:
# the chat keeps it (``chat.transport.stream_entry``) and every module asks it here.
LIVE_READ = "live_read"


def kept_read_subject() -> str | None:
    """The subject the turn's read, settled, names ("physics"), or None: no read kept, one
    still out, one that failed or named none. Nothing is waited for."""
    read = kept_for_turn(LIVE_READ)
    if not isinstance(read, asyncio.Future) or not read.done() or read.cancelled():
        return None
    if read.exception() is not None:
        return None
    subject = getattr(read.result(), "subject", None)
    return subject if isinstance(subject, str) else None


def readings_declined() -> bool:
    """True when this turn's pool read gave up and every reading returns its declined value."""
    memo = _MEMO.get()
    return memo is not None and _DECLINED in memo


def first_read(marker: tuple[Any, ...]) -> bool:
    """True the first time this turn asks ``marker``; a read that ran need not run again."""
    memo = _MEMO.get()
    if memo is None:
        memo = {}
        _MEMO.set(memo)
    if marker in memo:
        return False
    memo[marker] = True
    return True


def _record[T](
    fn: Callable[..., T],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    seed: dict[tuple[Any, ...], Any],
) -> tuple[T, dict[tuple[Any, ...], Any]]:
    """Run in a pool worker: call ``fn`` with the turn's readings so far; return the new ones."""
    token = _MEMO.set(dict(seed))
    try:
        result = fn(*args, **kwargs)
        recorded = _MEMO.get() or {}
        return result, {key: value for key, value in recorded.items() if key not in seed}
    finally:
        _MEMO.reset(token)


def _key(
    name: str, signature: inspect.Signature, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> tuple[Any, ...] | None:
    """The reading's arguments with defaults filled in; None when one is unhashable."""
    try:
        bound = signature.bind(*args, **kwargs)
    except TypeError:
        return None
    bound.apply_defaults()
    key = (name, tuple(bound.arguments.items()))
    try:
        hash(key)
    except TypeError:
        return None
    return key


def _fresh[T](value: T) -> T:
    """A caller's own copy: a kept intent must not change what the next caller reads."""
    return value if isinstance(value, _IMMUTABLE) else copy.deepcopy(value)


def _note_if_on_loop(name: str) -> None:
    """A reading computed on the event loop for production code: log it (tests fail on it)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    owner = _nearest_coroutine()
    if owner is None or owner.startswith("app.tests") or not owner.startswith("app."):
        return
    for hook in on_loop_hooks:
        hook(name, owner)
    now = time.monotonic()
    if now - _last_logged.get(name, -_LOG_EVERY_SECONDS) >= _LOG_EVERY_SECONDS:
        _last_logged[name] = now
        logger.warning("reading %s ran on the event loop (from %s)", name, owner)


def _nearest_coroutine() -> str | None:
    """``module.function`` of the innermost ``async def`` on the stack: who reads on the loop."""
    frame: FrameType | None = sys._getframe(2)
    while frame is not None:
        if frame.f_code.co_flags & _COROUTINE_FLAGS:
            module: str = frame.f_globals.get("__name__", "")
            return f"{module}.{frame.f_code.co_name}"
        frame = frame.f_back
    return None
