"""Which of the frames a signal handler interrupted run a finalizer (``core/loop_budget``).

A ``__del__``, a weakref callback, a ``gc.callbacks`` entry and whatever the collector runs are
called from C code that swallows what they raise, reporting it to ``sys.unraisablehook``: an
exception raised there is lost, and the finalizer is left half done (a socket never closed).
``place(frame, top)`` reads the frames between ``frame``, the one interrupted, and ``top``: is
any of them a finalizer's, and which of them the work resumes in once the finalizers return.
"""

from __future__ import annotations

import gc
import sys
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from inspect import CO_VARARGS
from types import CodeType, FrameType
from weakref import ReferenceType

# The thread the collector runs in, and the frame it interrupted, between its "start" and
# "stop" callbacks: every frame inside that one runs for the collector.
_collecting: int | None = None
_interrupted: FrameType | None = None


def _on_gc(phase: str, _info: dict[str, int]) -> None:
    global _collecting, _interrupted
    if phase == "start":
        _collecting = threading.get_ident()
        _interrupted = sys._getframe(0).f_back
    else:
        _collecting = None
        _interrupted = None


def install() -> None:
    """The collector's callback, once and for good: first in ``gc.callbacks``, so the other
    entries run already marked at "start" (at "stop" they run after it, and are read by
    their code)."""
    if _on_gc not in gc.callbacks:
        gc.callbacks.insert(0, _on_gc)


@dataclass(frozen=True)
class Place:
    """Where a frame stands. ``safe``: no finalizer runs between it and the top.
    ``resumers``: the code of the frames past the outermost finalizer, where the work goes
    on once the finalizers return (all of them when ``safe``)."""

    safe: bool
    resumers: tuple[CodeType, ...]


def place(
    frame: FrameType, top: FrameType, *, hooks: Iterable[object], skip: frozenset[CodeType]
) -> Place | None:
    """Where ``frame`` stands below ``top``; None when ``top`` is not among its callers.

    ``hooks``: more callables whose frames run as a finalizer's (the unraisable hooks).
    ``skip``: code never named a resumer.
    """
    codes = {_code_of(entry) for entry in (*gc.callbacks, *hooks)}
    collecting = _collecting == threading.get_ident()
    interrupted = _interrupted
    safe = True
    resumers: list[CodeType] = []
    current: FrameType | None = frame
    while current is not None and current is not top:
        if collecting and current is interrupted:
            collecting = False
        if collecting or _runs_finalizer(current, codes):
            safe = False
            resumers.clear()
        elif current.f_code not in skip:
            resumers.append(current.f_code)
        current = current.f_back
    return None if current is None else Place(safe, tuple(resumers))


def _runs_finalizer(frame: FrameType, codes: set[CodeType | None]) -> bool:
    """A ``__del__``, one of ``codes``, or a weakref callback (handed its dead reference)."""
    code = frame.f_code
    if code.co_name == "__del__" or code in codes:
        return True
    local = frame.f_locals
    args = [local.get(name) for name in code.co_varnames[: code.co_argcount]]
    if code.co_flags & CO_VARARGS:
        args.extend(local.get(code.co_varnames[code.co_argcount + code.co_kwonlyargcount], ()))
    return any(isinstance(arg, ReferenceType) and arg() is None for arg in args)


def _code_of(entry: object) -> CodeType | None:
    """The code a callable runs: a function's, a method's, a partial's, a callable object's."""
    entry = getattr(entry, "func", entry)
    entry = getattr(entry, "__func__", entry)
    code = getattr(entry, "__code__", None)
    if code is None and callable(entry):
        code = getattr(type(entry).__call__, "__code__", None)
    return code if isinstance(code, CodeType) else None
