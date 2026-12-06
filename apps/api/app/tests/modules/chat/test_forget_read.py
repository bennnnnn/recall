"""A forget the rule's words miss is the forget read's: the server forgets before the reply.

daniel#78, #129 and #131 (live chat, 2026-12-03): "and forget the wifi thing thats fixed",
"ok. also forget the thing about my niece doing physics, not important" and "i told you to
forget the wifi thing already, its fixed. why is it back" deleted nothing, and the reply
said it could not edit memory from chat and sent the user to Settings.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.readings import begin_turn, keep_for_turn
from app.models.routing_lanes import ROUTING
from app.modules.chat.decision import memory_odds
from app.modules.chat.decision.forget_read import FORGET_QUESTION, FORGET_READ, start_forget_read
from app.modules.chat.prompt import prompt_memory
from app.modules.memory.chat_command import ChatMemoryDone

_NIECE = "ok. also forget the thing about my niece doing physics, not important"


def _kept(odds: float | None) -> None:
    async def read() -> float | None:
        return odds

    begin_turn()
    keep_for_turn(FORGET_READ, asyncio.create_task(read()))


def _user() -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), memory_enabled=True, memory_include_sensitive=False)


async def _apply(line: str) -> tuple[ChatMemoryDone | None, AsyncMock]:
    applied = AsyncMock(return_value=ChatMemoryDone(command="forget", outcome="nothing"))
    with (
        patch("app.modules.memory.chat_command.apply_chat_command", applied),
        patch("app.services.quota.global_spend_exceeded", AsyncMock(return_value=False)),
    ):
        done = await prompt_memory.apply_memory_command(
            _user(),  # type: ignore[arg-type]
            Settings(),
            line,
            chat_id=uuid4(),
            recent_messages=[],
        )
    return done, applied


async def test_a_forget_the_read_names_is_done_before_the_reply() -> None:
    _kept(0.99)
    done, applied = await _apply(_NIECE)
    assert done is not None and done.command == "forget"
    assert applied.await_args is not None
    assert applied.await_args.kwargs["command"] == "forget"


@pytest.mark.parametrize("odds", [0.05, None])
async def test_a_no_or_no_answer_leaves_the_line_alone(odds: float | None) -> None:
    _kept(odds)
    done, applied = await _apply(_NIECE)
    assert done is None
    applied.assert_not_awaited()


async def test_a_line_the_rule_reads_needs_no_read() -> None:
    begin_turn()
    done, applied = await _apply("forget that my laptop wifi keeps dropping")
    assert done is not None
    assert applied.await_args is not None
    assert applied.await_args.kwargs["command"] == "forget"


@pytest.mark.parametrize(
    "line",
    [
        "whats the capital of peru",  # names no removal
        "forget that my laptop wifi keeps dropping",  # the rule reads it
        "stop mentioning my job from now on",  # the rule reads it as a forget
        "forget everything you know about me",  # a reset: its card asks first
    ],
)
async def test_no_read_is_asked_where_it_could_change_nothing(line: str) -> None:
    begin_turn()
    read_on = Settings(live_read_enabled=True)
    assert start_forget_read(read_on, line, earlier=[], memory_on=True) is None


async def test_a_line_naming_a_removal_is_asked() -> None:
    begin_turn()
    with patch.object(memory_odds, "decider_odds", AsyncMock(return_value=0.9)):
        task = start_forget_read(
            Settings(live_read_enabled=True), _NIECE, earlier=[], memory_on=True
        )
        assert task is not None
        assert await task == 0.9
    assert start_forget_read(Settings(), _NIECE, earlier=[], memory_on=False) is None


def _reply(answers: dict[str, float]) -> SimpleNamespace:
    """The Decider's reply to the forget read's choice: each choice's probability."""
    return SimpleNamespace(
        answers={"memory": SimpleNamespace(noul=None, probabilities=answers)} if answers else {},
        usage=SimpleNamespace(cost=0.0),
    )


@pytest.mark.parametrize(
    ("capped", "cooling", "reply", "odds"),
    [
        (False, False, _reply({"forget": 0.93, "mute": 0.05}), pytest.approx(0.98)),
        # A stop-mentioning is a forget (owner, 2026-12-05).
        (False, False, _reply({"forget": 0.02, "mute": 0.97}), pytest.approx(0.99)),
        (False, False, _reply({"none": 0.99}), None),  # neither choice answered
        (True, False, _reply({"forget": 0.93}), None),  # past the day's spend cap
        (False, True, _reply({"forget": 0.93}), None),  # the Decider's breaker is open
        (False, False, _reply({}), None),  # no answer to the question
        (False, False, RuntimeError("down"), None),  # a failed call
    ],
)
async def test_the_decider_call_answers_or_says_nothing(capped, cooling, reply, odds) -> None:
    breakers = SimpleNamespace(cooling=frozenset({ROUTING.decider} if cooling else ()))
    if isinstance(reply, Exception):
        decide = AsyncMock(side_effect=reply)
    else:
        decide = AsyncMock(return_value=reply)
    with (
        patch("app.services.quota.global_spend_exceeded", AsyncMock(return_value=capped)),
        patch("app.services.model_health.read_breakers", AsyncMock(return_value=breakers)),
        patch("app.gateways.decider_gateway.decide", decide),
    ):
        got = await memory_odds.decider_odds(
            Settings(), _NIECE, [], FORGET_QUESTION, ("forget", "mute")
        )
    assert got == odds
