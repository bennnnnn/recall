"""Choosing the follow-up questions reads, on the event loop, only the subjects the turn
already read in the SymPy pool (golden rule 7; ``related_prompts._read_by_the_turn``).

The live chat (2026-12-09): the read named a problem from further back than the user lines
the turn reads (``follow_up_lines``), and its subject was read on the loop as the reply
finished. Such a turn's topic is read with its questions, in the pool.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.core import readings
from app.core.config import Settings
from app.core.readings import begin_turn
from app.modules.chat.follow_up_thread import Followed
from app.modules.chat.related import related_prompts
from app.modules.chat.related.related_prompts import schedule_related_prompts
from app.modules.chat.transport.stream_events import take_related_prompts_event
from app.modules.chat.turn_prep.reading import read_turn_message
from app.services.stem.problem_followup import FOLLOW_UP_LINES, follow_up_lines
from app.tests.fakes import isolated_settings

_QUESTION = "why do we multiply by the time?"
_PROBLEM = "a car speeds up from rest to 27 m/s in 9 seconds. how far does it go"


def _chat(lines_after: int) -> list[dict[str, str]]:
    """The problem, then ``lines_after`` exchanges of small talk."""
    chat = [{"role": "user", "content": _PROBLEM}, {"role": "assistant", "content": "121.5 m."}]
    for index in range(lines_after):
        chat += [
            {"role": "user", "content": f"ok cool number {index}"},
            {"role": "assistant", "content": "Sure."},
        ]
    return chat


@pytest.fixture
def on_loop(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What production code read on the loop, as the guard sees it."""
    seen: list[str] = []
    monkeypatch.setattr(readings, "_nearest_coroutine", lambda: "app.modules.chat.finish")
    monkeypatch.setattr(readings, "on_loop_hooks", [lambda name, _owner: seen.append(name)])
    return seen


@pytest.mark.asyncio
@pytest.mark.parametrize("lines_after", [1, FOLLOW_UP_LINES - 1, FOLLOW_UP_LINES])
@pytest.mark.parametrize("regenerate", [False, True])
async def test_a_named_problem_is_never_read_on_the_loop(
    on_loop: list[str],
    fake_redis: Any,
    monkeypatch: pytest.MonkeyPatch,
    lines_after: int,
    regenerate: bool,
) -> None:
    # The turn's own read, from the window each transport passes: a new turn's ends on its
    # own line, a regenerate's on the reply it redoes (review 2 of #2968).
    async def questions(*_: Any, **__: Any) -> list[str]:
        return []

    monkeypatch.setattr(related_prompts, "generate_related_questions", questions)
    prior = _chat(lines_after)
    own = [SimpleNamespace(role="user", content=_QUESTION)]
    if regenerate:
        own.append(SimpleNamespace(role="assistant", content="The reply being redone."))
    window = [SimpleNamespace(**message) for message in prior] + own
    begin_turn()
    await read_turn_message(_QUESTION, window, isolated_settings())
    task = schedule_related_prompts(
        fake_redis,
        Settings(),
        message_id="m1",
        question=_QUESTION,
        answer="Distance is the average speed times the time.",
        prior=prior,
        followed=Followed(_PROBLEM),
    )
    if task is not None:
        await take_related_prompts_event(task)
    assert on_loop == []


def test_the_lines_a_follow_up_reaches_are_the_last_four_users() -> None:
    lines = follow_up_lines(_chat(FOLLOW_UP_LINES))
    assert len(lines) == FOLLOW_UP_LINES
    assert _PROBLEM not in lines
    assert follow_up_lines(_chat(1)) == ("ok cool number 0", _PROBLEM)
