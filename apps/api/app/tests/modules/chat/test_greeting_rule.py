"""Every greeting, in any language and on any path, met as a friend texts back.

#2865 gave "Hi" the friend line, but only the light path reads it: "hi", "yo" and the like.
"Good morning!!" got "Good morning! ☀️ I hope you're off to a good start today. How can I help
you?" (sofia#90, 2026-12-06), and "holaa buenos días" got "¡Hola! ☀️ ¿En qué te puedo ayudar
hoy?" (sofia#1): any other greeting is built in full, as ordinary chat or as play, and Claude
Haiku answered it as a help desk on 55 of 96 probes of those prompts. The rule rides the first
system message of every turn, so no greeting needs a word list to be met as one.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.modules.chat.prompt_constants import GREETING_RULE, TONE_RULES
from app.modules.chat.prompt_constants.everyday import EVERYDAY_RULES
from app.tests.modules.chat.test_prompt_cache_layout import _real_prompt


def test_the_rule_is_its_own_line_for_greetings_in_any_language() -> None:
    assert EVERYDAY_RULES.count(GREETING_RULE) == 1
    assert GREETING_RULE not in TONE_RULES
    assert "in any language" in GREETING_RULE
    assert "help desk" in GREETING_RULE
    assert "Hi again!" in GREETING_RULE


@pytest.mark.asyncio
async def test_a_greeting_after_a_greeting_carries_the_rule_with_its_repeat() -> None:
    history = (("user", "hi"), ("assistant", "Hey! What's up?"))
    messages: list[dict[str, Any]] = await _real_prompt("hi", history)
    assert GREETING_RULE in messages[0]["content"]
    assert "What's up?" not in GREETING_RULE


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    ["Good morning!!", "holaa buenos días", "yo", "Bonjour !", "hey good morning"],
)
async def test_every_greeting_carries_the_rule_in_the_first_message(text: str) -> None:
    messages: list[dict[str, Any]] = await _real_prompt(text)
    assert GREETING_RULE in messages[0]["content"]
