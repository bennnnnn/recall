"""A maths word problem held to the server's answer to a model's reading (2026-11-30).

Word problems were read by rules on their words: "3 pencils cost $1.20. How many pencils can
I buy for $4?" was a checked 1.6, and "how much do 10 cost?" a checked "4" with no dollar
sign. Now a model writes the problem down beside the reply (``math.formal_read``) and the
server solves it. The reply's card is never swapped for the server's when they agree: it is
checked, and a sum of money is written in its currency to the cent. A card no right working
reaches (Free wrote "4 / 0.40", then **20 pencils**, 3 times in 10) gets the server's value;
a card the reply's own working reaches stands, unchecked (owner's rule).
"""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.models.orm import User
from app.modules.chat import formal_turn
from app.modules.chat.finalize_passes import FinalizeState
from app.modules.chat.turn_decision import TurnDecision
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext
from app.modules.math import formal_read
from app.services.formal.answer import FormalAnswer, FormalValue
from app.tests.modules.chat.chat_test_support import turn_deps

_COUNT = "3 pencils cost $1.20. How many pencils can I buy for $4?"
_COST = "3 pencils cost $1.20, how much do 10 cost?"
_WORKING = (
    "**Given**\n3 pencils cost $1.20, total budget is $4\n\n**Solution**\n"
    "$c = \\frac{1.20}{3} = 0.40$\n\n$n = \\frac{4}{0.40}$\n\n**Answer**\n\n"
)


def _card(value: str) -> str:
    return f"```answer\n{value}\n```"


def _ctx(line: str, subject: str = "maths") -> StreamContext:
    user = User(id=uuid4(), name="Bini", plan="free", emoji_use="some", locale="en")
    ctx = StreamContext(
        user_id=user.id,
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[{"role": "user", "content": line}],
        run_title=False,
        user_message_content=line,
        reserved_tokens=0,
        max_output_tokens=0,
        user_timezone="UTC",
        user=user,
    )
    read: asyncio.Future[TurnDecision | None] = asyncio.get_event_loop().create_future()
    read.set_result(TurnDecision(live=False, think=False, subject=subject))  # type: ignore[arg-type]
    ctx.live_read = read  # type: ignore[assignment]
    return ctx


def _settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def _server(monkeypatch: pytest.MonkeyPatch, value: FormalValue) -> list[str]:
    asked: list[str] = []

    async def worked(question: str, settings: Settings) -> FormalAnswer:
        asked.append(question)
        return FormalAnswer(values=(value,))

    monkeypatch.setattr(formal_read, "formal_answer", worked)
    return asked


async def _finalized(ctx: StreamContext, reply: str, settings: Settings | None = None) -> str:
    settings = settings or _settings()
    ctx.formal = formal_turn.start_formal(settings, ctx)
    state = FinalizeState(
        deps=turn_deps(),
        settings=settings,
        ctx=ctx,
        raw=reply,
        text=reply,
        usage={},
        outcome=TurnOutcome(),
        was_cancelled=False,
        should_cancel=None,
    )
    return await formal_turn.attach_formal(state)


_TEN = FormalValue("", "n", 10.0, "", 10.0, 10.0, (1.2, 3.0, 4.0), agrees=True)
_FOUR_DOLLARS = FormalValue("", "c2", 4.0, "currency:$", 4.0, 4.0, (1.2, 3.0, 10.0), agrees=True)


async def test_a_card_that_agrees_is_checked_as_written(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = _server(monkeypatch, _TEN)
    text = await _finalized(_ctx(_COUNT), _WORKING + _card("10\\ \\text{pencils}"))
    assert text.endswith(_card("verified: true\n10\\ \\text{pencils}"))
    assert asked == [_COUNT]


@pytest.mark.parametrize("card", ["\\$4", "4", "\\$4.00", "4\\ \\text{dollars}"[:1]])
async def test_a_sum_of_money_that_agrees_is_checked_to_the_cent(
    monkeypatch: pytest.MonkeyPatch, card: str
) -> None:
    _server(monkeypatch, _FOUR_DOLLARS)
    reply = (
        "**Given**\n3 pencils cost $1.20\n\n**Solution**\n$1.20 \\div 3 = 0.40$\n\n"
        "$0.40 \\times 10 = 4$\n\n**Answer**\n\n" + _card(card)
    )
    text = await _finalized(_ctx(_COST), reply)
    assert text.endswith(_card("verified: true\n\\$4.00"))


async def test_a_result_written_down_wrong_gets_the_server_s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Free's slip: working right to 4 / 0.40, then **20 pencils**."""
    _server(monkeypatch, _TEN)
    text = await _finalized(_ctx(_COUNT), _WORKING + _card("20\\ \\text{pencils}"))
    assert "20" not in text.split("**Answer**")[1]
    assert text.endswith(_card("verified: false\n10"))


async def test_a_broken_chain_is_a_slip_not_a_working(monkeypatch: pytest.MonkeyPatch) -> None:
    _server(monkeypatch, _TEN)
    reply = (
        "**Given**\n3 pencils cost $1.20, budget $4\n\n**Solution**\n$c = 1.20 \\div 3 = 0.40$"
        "\n\n$n = \\frac{4}{0.40} = 10 \\times 2 = 20$\n\n**Answer**\n\n" + _card("20")
    )
    text = await _finalized(_ctx(_COUNT), reply)
    assert text.endswith(_card("verified: false\n10"))


async def test_a_card_its_own_working_reaches_stands(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reply read the problem its own way and worked it right: never stamped over."""
    _server(monkeypatch, _TEN)
    reply = (
        "**Given**\nA pencil costs $1.20 for 6, budget $4\n\n**Solution**\n"
        "$c = \\frac{1.20}{6} = 0.20$\n\n$n = \\frac{4}{0.20} = 20$\n\n**Answer**\n\n" + _card("20")
    )
    assert await _finalized(_ctx(_COUNT), reply) == reply


async def test_the_maths_switch_turns_it_off(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = _server(monkeypatch, _TEN)
    reply = _WORKING + _card("20")
    settings = _settings(math_formal_reader_enabled=False)
    assert await _finalized(_ctx(_COUNT), reply, settings) == reply
    assert asked == []
