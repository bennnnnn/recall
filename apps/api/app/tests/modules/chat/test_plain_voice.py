"""A reply names what the user sees and says only its settled answer.

From the 590-turn live test (2026-12-03): replies spoke of the app's parts ("my card listed the
wrong numbers", maya#6; "The verified answer is 3.33 A", aisha#32; "the web search results don't
show…", daniel#80) and thought aloud ("Wait, that doesn't match what you just said", maya#14).
The rule is in the first system message, which every turn of every model carries.
"""

from __future__ import annotations

import pytest

from app.modules.chat.prompt.prompt_leaks import drop_prompt_lines
from app.modules.chat.prompt_constants import NO_SELF_TALK_RULE
from app.tests.modules.chat.test_prompt_cache_layout import _real_prompt


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "wait today is thursday lol. i meant next thursday. and friday is the 4th not the 5th",
        "what rate are you using? 780 seems off",
        "where did 3.33 A come from",
    ],
)
async def test_the_failing_turns_carry_the_plain_voice_rule(text: str) -> None:
    messages = await _real_prompt(text)
    assert NO_SELF_TALK_RULE in messages[0]["content"]


@pytest.mark.parametrize(
    "line",
    [
        "Use the calculator below to try a 24-month term.",
        "You're right, my question was wrong: none of the options matches.",
    ],
)
def test_the_words_it_asks_for_are_never_taken_for_a_prompt_leak(line: str) -> None:
    assert drop_prompt_lines(line) == line
