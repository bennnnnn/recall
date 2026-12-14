"""How the finalize passes use the loop's budget (``core/loop_budget``), each wire of it.

A pass past its step fails as its kind does; the safety net it falls back on (a closed strip,
the fallback's safety passes) runs unbounded, so a spent budget never saves an empty reply;
the to-do pass keeps the finished reply; text passes back to back give the loop a turn; and a
task a pass starts (a status-announced step) is held to the pass's budget too.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.core.loop_budget import LoopBudget
from app.modules.chat.finalize import finalize_passes
from app.modules.chat.finalize.finalize_contracts import EFFECT, TEXT
from app.modules.chat.finalize.finalize_passes import (
    FinalizePass,
    FinalizeState,
    run_finalize_passes,
)
from app.modules.chat.transport.stream_status import announced_if_slow
from app.tests.modules.chat.test_finalize_speed import _state

# They assert on the wall clock, so CI runs them alone (``test_wall_clock_marks``).
pytestmark = pytest.mark.wall_clock

# Quadratic: about 30 s on this run, far past every budget here.
_SLOW = re.compile(r"\s+$")
_RUN = " " * 200_000 + "x"


def _cpu(seconds: float) -> None:
    """Hold the loop thread's CPU for ``seconds``: work a budget would stop."""
    end = time.thread_time() + seconds
    while time.thread_time() < end:
        pass


def _spent(state: FinalizeState) -> FinalizeState:
    """``state`` with its budget spent: each step gets only the 50 ms floor."""
    state.loop_budget = LoopBudget(step=1.0, total=0.1, spent=0.2)
    return state


def _slow_pass(state: FinalizeState) -> str:
    _SLOW.search(_RUN)
    return state.text + " (changed)"


def _slow_closed_strip(text: str) -> str:
    """A safety strip that takes longer than the floor, as a long reply's can."""
    _cpu(0.15)
    return text + " [stripped]"


async def test_a_safety_pass_past_its_budget_strips_closed_and_goes_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its strip runs unbounded: under the spent budget's floor it would have raised, and the
    reply fallen back (review of #3066)."""
    safety = FinalizePass("safety", _slow_pass, closed=_slow_closed_strip, kind=TEXT)
    monkeypatch.setattr(finalize_passes, "FINALIZE_PASSES", (safety,))
    state = _spent(_state("The answer is 42."))
    assert await run_finalize_passes(state) is True
    assert state.text == "The answer is 42. [stripped]"


async def test_a_fallback_past_its_budget_saves_the_stripped_text_never_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An effect pass that times out falls back; the fallback's safety pass times out too, and
    its strip, unbounded, still gives a text (review of #3066: it saved "")."""
    effect = FinalizePass("effect", _slow_pass, kind=EFFECT)
    safety = FinalizePass("safety", _slow_pass, closed=_slow_closed_strip, kind=TEXT)
    monkeypatch.setattr(finalize_passes, "FINALIZE_PASSES", (effect, safety))
    state = _spent(_state("The answer is 42."))
    assert await run_finalize_passes(state) is False
    assert state.text.endswith("[stripped]")
    assert "(changed)" not in state.text


async def test_a_to_do_pass_past_its_budget_keeps_the_finished_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def slow_todo_pass(*_args: Any) -> str:
        await asyncio.sleep(0)
        _SLOW.search(_RUN)
        return "the to-do pass's text"

    monkeypatch.setattr(finalize_passes, "apply_todo_pass", slow_todo_pass)
    state = _state("The finished reply.")
    state.loop_budget = LoopBudget(step=0.1, total=1.0)
    start = time.perf_counter()
    assert await finalize_passes._todo_pass(state) == "The finished reply."
    assert time.perf_counter() - start < 1.0


async def test_text_passes_back_to_back_give_the_loop_a_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Four 40 ms text passes in a row: the loop gets a turn between them, so it waits on one
    at a time, never all four (``_HOLD_SLICE_SECONDS``)."""

    def busy(state: FinalizeState) -> str:
        _cpu(0.04)
        return state.text

    passes = tuple(FinalizePass(f"busy_{index}", busy, kind=TEXT) for index in range(4))
    monkeypatch.setattr(finalize_passes, "FINALIZE_PASSES", passes)
    gaps: list[float] = []

    async def heartbeat() -> None:
        last = time.perf_counter()
        while True:
            await asyncio.sleep(0.002)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    state = _state("x = 4")
    beat = asyncio.create_task(heartbeat())
    await asyncio.sleep(0.01)
    assert await run_finalize_passes(state) is True
    await asyncio.sleep(0.01)  # the heartbeat records the gap the last pass left
    beat.cancel()
    assert max(gaps) < 0.1  # one pass at a time (~40 ms), never all four (~160 ms)


async def test_a_task_a_pass_announces_is_held_to_the_pass_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``announced_if_slow`` runs its work in a task of its own: under a reply's passes it is
    held to their budget, and the pass fails as its kind does (review of #3066)."""

    async def searched() -> str:
        await asyncio.sleep(0)
        _SLOW.search(_RUN)
        return "searched"

    async def announcing(state: FinalizeState) -> str:
        return await announced_if_slow(searched(), AsyncMock(), "searching", after_seconds=5)

    effect = FinalizePass("announced", announcing, kind=EFFECT)
    monkeypatch.setattr(finalize_passes, "FINALIZE_PASSES", (effect,))
    state = _state("The answer is 42.")
    state.loop_budget = LoopBudget(step=0.1, total=1.0)
    start = time.perf_counter()
    assert await run_finalize_passes(state) is False
    assert time.perf_counter() - start < 1.5
    assert "searched" not in state.text


async def test_outside_a_reply_an_announced_task_is_never_held() -> None:
    async def short() -> str:
        await asyncio.sleep(0)
        return "done"

    assert await announced_if_slow(short(), AsyncMock(), "searching") == "done"
