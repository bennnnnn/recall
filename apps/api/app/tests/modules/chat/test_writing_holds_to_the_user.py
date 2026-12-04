"""A draft holds to what the user said, and a piece written for them to use is one card.

From the 590-turn live test (2026-12-03), each turn's real words: a text to a strict coach kept
"See you Saturday" after "i work saturdays tho" (maya#102, #103); an essay draft added "the
baby survived" and claimed ~470 words for 405 (aisha#19); a best man's speech came as loose
text (daniel#110). None of those turns read as a draft by its words alone, so the facts rule
rides in the first system message, which every turn carries. The card rule is the owner's
(2026-11-09: anything the user would copy is a card, never loose text), said once
(``DRAFT_CARD_RULE``) in each drafting hint a turn gets, so no two hints disagree.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.modules.chat.prompt_constants.care import CAREFUL_CONTENT_RULE
from app.modules.chat.prompt_constants.writing import (
    COPY_DELIVERABLE_HINT,
    DRAFT_CARD_RULE,
)
from app.modules.turn_reading.writing_kind import writing_request_kind
from app.tests.modules.chat.test_prompt_cache_layout import _real_prompt

_COACH_DRAFT = (
    "```message\nGood afternoon Coach,\n\nI won't be able to make it to practice Friday. I have "
    "a dentist appointment I wasn't able to move.\n\nI'll be back at practice Saturday.\n\n"
    "Thank you for understanding,\nMaya\n```"
)
# Words of the old rules that kept a piece out of a card: none may reach a writing turn.
_CONTRADICTIONS = (
    "Do not use a copy fence unless",
    "not an article, paragraph, essay, letter",
    "articles, paragraphs, essays, or math",
    "put only the send-ready text in one ```email or ```message fence",
)


def _system(messages: list[dict[str, Any]]) -> str:
    return "\n".join(str(m["content"]) for m in messages if m["role"] == "system")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "history"),
    [
        (
            "i work saturdays tho lol and its a text not an email, make it shorter",
            (
                (
                    "user",
                    "can u write a text to my coach saying i cant come to practice friday bc i "
                    "have a dentist appt. coach is kinda strict",
                ),
                ("assistant", _COACH_DRAFT),
            ),
        ),
        (
            "ugh ok you're right. fine can you just draft the whole thing using the outline, ~480 "
            "words, and ill rewrite it in my voice after",
            (),
        ),
        ("how many words is the whole thing so far", ()),
    ],
)
async def test_the_failing_turns_carry_the_writing_rule(
    text: str, history: tuple[tuple[str, str], ...]
) -> None:
    messages = await _real_prompt(text, history)
    assert CAREFUL_CONTENT_RULE in messages[0]["content"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "write a speech to persuade my class to recycle more",
        "im best man at my boy marcus wedding in feb. can you help me write a speech, like 2 "
        "min. we met working at the warehouse",
        "write a short essay about climate change",
        "write my landlord an email about the broken heater",
    ],
)
async def test_a_piece_to_use_gets_the_card_rule_and_nothing_against_it(text: str) -> None:
    system = _system(await _real_prompt(text))
    # The card rule, said as the drafting hints say it, and nothing older that contradicts it.
    assert DRAFT_CARD_RULE in system or COPY_DELIVERABLE_HINT in system
    for old in _CONTRADICTIONS:
        assert old not in system, old


@pytest.mark.parametrize(
    "text",
    [
        "how do i write a good speech?",
        "my speech is tomorrow and im nervous",
        "write a speech recognition script in python",
        "create a toast in flutter",
    ],
)
def test_talk_about_a_speech_or_code_named_after_one_is_no_draft(text: str) -> None:
    assert writing_request_kind(text) is None
