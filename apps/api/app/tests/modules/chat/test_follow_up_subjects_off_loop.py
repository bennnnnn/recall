"""The subjects the follow-up questions ask of earlier lines are read in the SymPy pool, never
on the event loop (golden rule 7; ``follow_up_thread.read_thread_subjects``).

The live chat (2026-12-09): after "can u explain what the electron transport chain does in
like 3 sentences", choosing the follow-ups read the subject of a problem the turn had not
read, on the loop, as the reply finished.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core import readings
from app.core.readings import begin_turn, read_off_loop
from app.modules.chat.follow_up_thread import (
    Followed,
    read_thread_subjects,
    subject_for_related,
    thread_problem,
)

_QUESTION = "why do we multiply by the time?"
_PROBLEM = "a car speeds up from rest to 27 m/s in 9 seconds. how far does it go"
_PRIOR = [
    SimpleNamespace(role="user", content=_PROBLEM),
    SimpleNamespace(role="assistant", content="It goes 121.5 m."),
]


@pytest.fixture
def on_loop(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What production code read on the loop, as the guard sees it."""
    seen: list[str] = []
    monkeypatch.setattr(readings, "_nearest_coroutine", lambda: "app.modules.chat.finish")
    monkeypatch.setattr(readings, "on_loop_hooks", [lambda name, _owner: seen.append(name)])
    return seen


@pytest.mark.asyncio
@pytest.mark.parametrize("followed", [None, Followed(_PROBLEM)])
async def test_the_lines_follow_ups_ask_about_are_read_off_the_loop(
    on_loop: list[str], followed: Followed | None
) -> None:
    begin_turn()
    await read_off_loop(subject_for_related, _QUESTION, timeout=5)
    await read_thread_subjects(_QUESTION, _PRIOR, followed)
    assert thread_problem(_QUESTION, _PRIOR, followed=followed) == _PROBLEM
    assert on_loop == []


@pytest.mark.asyncio
async def test_without_them_the_earlier_line_is_read_on_the_loop(on_loop: list[str]) -> None:
    # The control: the turn read only its own message.
    begin_turn()
    await read_off_loop(subject_for_related, _QUESTION, timeout=5)
    thread_problem(_QUESTION, _PRIOR, followed=Followed(_PROBLEM))
    assert on_loop
