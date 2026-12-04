"""Everyday sums no solver checks are written out, so a slip shows.

From the 590-turn live test (2026-12-03), the real messages: a budget redone with the wrong
rent (daniel#123), a mortgage's "$136 x 4000" (daniel#138), a savings plan defended at the
wrong figure (daniel#13), two monthly amounts in one reply (leo#22, #23).
"""

from __future__ import annotations

import pytest

from app.modules.chat.prompt_constants.care import CAREFUL_CONTENT_RULE
from app.tests.modules.chat.test_prompt_cache_layout import _real_prompt


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "yea. ana and i talked and her mom can watch mateo 2 days a week so daycare drops to "
        "like 650. redo the budget with that",
        "25 bucks of mortgage per dollar sounds off. 136 a month more room should be way more "
        "than 3400 of house no?",
        "what rate are you using? 780 seems off",
        "i wanna have 2000 saved by august for when i transfer to asu, how much a month is that",
        "wait is it 400 or 250 lol",
    ],
)
async def test_the_failing_turns_carry_the_shown_sums_rule(text: str) -> None:
    messages = await _real_prompt(text)
    assert CAREFUL_CONTENT_RULE in messages[0]["content"]
