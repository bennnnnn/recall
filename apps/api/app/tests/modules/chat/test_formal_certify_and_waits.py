"""What a second company's reading may check, which company reads, and how long the second
reading may hold the reply (review of #3129, second round).

- A card is checked only in its own unit: 0.26° is no statement of 14.93°, whatever 14.93° is
  in radians, nor 0.84 % of 84 %.
- The reader is chosen once the read has moved the reply's lane: a reader of the rules'
  model's company may be the reply's own.
- The second reading's wait is what is left of the one deadline every wait beside the reply
  shares, the figure's and the chart's included.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from typing import Any

import pytest

from app.modules.chat import formal_turn
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.physics import formal_read
from app.services.formal.answer import FormalAnswer
from app.tests.modules.chat.test_formal_tiebreak import (
    _CROWBAR,
    _CROWBAR_REPLY,
    _CROWBAR_SETUP,
    _reading,
)
from app.tests.modules.chat.test_formal_tiebreak import _ctx as _tiebreak_ctx
from app.tests.modules.chat.test_formal_turn import (
    _answer,
    _card,
    _ctx,
    _finalized,
    _read,
    _settings,
    _state,
    _value,
)
from app.tests.modules.chat.test_formal_two_readers import _reads_as

_ANGLE = 14.931417178137552


@pytest.mark.parametrize(
    ("unit", "server", "shown", "checked"),
    [
        # The server's value in another unit of the card's kind is no statement of it.
        ("degree", _ANGLE, "0.26^\\circ", False),  # 14.93° in radians, carded in degrees
        ("degree", _ANGLE, "14.93^\\circ", True),
        ("percent", 84.0, "0.84\\%", False),  # 84 % as a fraction, carded in percent
        ("percent", 84.0, "84.00\\%", True),
        ("", 0.84, "84\\%", True),
    ],
)
async def test_a_card_is_checked_only_in_its_own_unit(
    monkeypatch: pytest.MonkeyPatch, unit: str, server: float, shown: str, checked: bool
) -> None:
    _reads_as(monkeypatch, _answer(_value(server, unit)))
    reply = "Worked out:\n\n**Answer**\n\n" + _card(shown)
    text = await _finalized(_ctx(live_read=_read()), reply)
    assert ("verified: true" in text) is checked
    assert shown in text


async def test_the_reader_is_chosen_once_the_read_has_moved_the_lane(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The rules chose free-chat, the read moved the reply to smart-chat: the reader is of
    another company than smart-chat's, never smart-chat's own (review of #3129)."""
    readers = _reads_as(monkeypatch, FormalAnswer())
    read: asyncio.Future[TurnDecision | None] = asyncio.get_running_loop().create_future()
    ctx = _ctx(live_read=read, model="free-chat")
    task = formal_turn.start_formal(_settings(), ctx)
    assert task is not None
    read.set_result(TurnDecision(live=False, think=False, subject="physics"))
    for _ in range(5):
        await asyncio.sleep(0)
    assert readers == []  # the read is in, the lane not yet chosen
    ctx.model = "smart-chat"  # ``decide_from_the_read`` moves the lane after the tool loop
    ctx.lane_chosen.set()
    await task
    assert readers == ["free-chat"]


@pytest.mark.wall_clock
async def test_the_second_reading_waits_only_what_the_shared_deadline_leaves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A figure waited 0.3 s of the turn's 0.4: the second reading gets the 0.1 left, not
    0.4 of its own from when the formal pass began (review of #3129)."""
    right = _reading(_CROWBAR, _CROWBAR_SETUP)
    asked: list[str | None] = []

    async def read(_question: str, _settings: Any, *, model_alias: str | None = None) -> Any:
        asked.append(model_alias)
        if len(asked) > 1:
            await asyncio.sleep(5.0)
        return replace(right, reader=model_alias or "")

    monkeypatch.setattr(formal_read, "formal_answer", read)
    settings = _settings(formal_wait_seconds=0.4, formal_tiebreak_wait_seconds=2.0)
    ctx = _tiebreak_ctx(_CROWBAR, live_read=_read())
    ctx.formal = formal_turn.start_formal(settings, ctx)
    ctx.lane_chosen.set()
    await asyncio.sleep(0.05)  # the first reading is in
    state = _state(ctx, _CROWBAR_REPLY, settings)
    state.beside_waits_from = time.monotonic() - 0.3  # the figure's wait
    started = time.monotonic()
    text = await formal_turn.attach_formal(state)
    assert asked == ["free-chat", "tiebreak-model"]
    assert time.monotonic() - started < 0.25
    assert text == _CROWBAR_REPLY
