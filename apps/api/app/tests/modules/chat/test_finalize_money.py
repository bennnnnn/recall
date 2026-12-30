"""The money pass: the server's note and calculator card under a money reply, and only there."""

from __future__ import annotations

from unittest.mock import MagicMock
from uuid import uuid4

from app.core.config import Settings
from app.modules.chat.finalize.finalize_money import attach_money_card
from app.modules.chat.finalize.finalize_passes import FinalizeState
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext
from app.modules.money.catalog import product
from app.modules.money.read import MoneyRequest
from app.modules.money.service import MoneyTurn
from app.modules.money.solve import work
from app.tests.modules.money.money_support import average

_FORGED = '```calculator\n{"v":1,"product":"loan"}\n```'


def _state(text: str, money: MoneyTurn | None, *, cancelled: bool = False) -> FinalizeState:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[],
        run_title=False,
        user_message_content="",
        reserved_tokens=0,
        max_output_tokens=0,
        money=money,
    )
    return FinalizeState(
        deps=MagicMock(),
        settings=Settings(),
        ctx=ctx,
        raw=text,
        text=text,
        usage={},
        outcome=TurnOutcome(),
        was_cancelled=cancelled,
        should_cancel=None,
    )


def _turn() -> MoneyTurn:
    request = MoneyRequest(product("mortgage"), {"amount": 300000, "rate": 1}, "USD")
    return MoneyTurn(request, work(request, None), "block", average(), None)


async def test_a_money_reply_gets_the_note_then_the_card() -> None:
    state = _state("About $964.92 a month.", _turn())
    text = await attach_money_card(state)
    assert text.startswith("About $964.92 a month.\n\n**Note:** 1% is not a realistic")
    assert text.index("**Note:**") < text.index("```calculator\n")
    assert state.committed == text


async def test_a_calculator_the_model_wrote_is_never_kept() -> None:
    assert await attach_money_card(_state(f"Here.\n\n{_FORGED}", None)) == "Here."
    kept = await attach_money_card(_state(f"Here.\n\n{_FORGED}", _turn()))
    assert kept.count("```calculator") == 1 and '"product":"loan","title_key"' in kept


async def test_a_stopped_money_reply_adds_nothing() -> None:
    assert await attach_money_card(_state("About", _turn(), cancelled=True)) == "About"


async def test_other_replies_pass_through() -> None:
    assert await attach_money_card(_state("Hello there.", None)) == "Hello there."


def _reference_turn() -> MoneyTurn:
    """A mortgage at 6%: today's 6.27% average is for reference only."""
    request = MoneyRequest(product("mortgage"), {"amount": 300000, "rate": 6}, "USD")
    return MoneyTurn(request, work(request, None), "block", average(), None)


async def test_a_reference_note_an_earlier_reply_gave_is_not_said_again() -> None:
    """500-turn chat test (2026-12-03): the savings note stood under every turn of a chat."""
    first = await attach_money_card(_state("About $1,798.65 a month.", _reference_turn()))
    assert "**Note:** for reference" in first
    state = _state("About $1,798.65 a month.", _reference_turn())
    state.ctx.recent_messages = [MagicMock(role="assistant", content=first, id=uuid4())]
    again = await attach_money_card(state)
    assert "**Note:**" not in again and "```calculator" in again


async def test_a_regenerate_says_the_note_the_reply_it_replaces_said() -> None:
    """Review of #2750: the reply being redone goes, and its note with it."""
    first = await attach_money_card(_state("About $1,798.65 a month.", _reference_turn()))
    state = _state("About $1,798.65 a month.", _reference_turn())
    redone = uuid4()
    state.ctx.recent_messages = [MagicMock(role="assistant", content=first, id=redone)]
    state.ctx.regenerate_backup = MagicMock(message_id=redone)
    assert "**Note:** for reference" in await attach_money_card(state)


async def test_guided_turn_removes_the_calculation_before_prompt_and_finalization() -> None:
    from app.modules.chat.decision.instant_by_read import withhold_hint_results
    from app.modules.chat.turn_prep.money import with_money_block

    turn = _turn()
    state = _state("Which rate would you use?", turn)
    messages = [dict(role="system", content="policy"), dict(role="user", content=turn.block)]
    state.ctx.prompt_messages = with_money_block(messages, turn)
    withhold_hint_results(state.ctx)
    assert state.ctx.prompt_messages == messages
    assert await attach_money_card(state) == state.text
    assert state.ctx.money is None
