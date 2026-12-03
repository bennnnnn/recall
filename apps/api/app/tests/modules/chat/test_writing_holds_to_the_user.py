"""A draft holds to what the user said, and a speech is a piece of writing.

From the 590-turn live test (2026-12-03), each turn's real words: a text to a strict coach kept
"See you Saturday" after "i work saturdays tho" (maya#102, #103); an essay draft added "the
baby survived" and claimed ~470 words for 405 (aisha#19); a best man's speech came as loose
text (daniel#110). None of those turns read as a draft by its words alone, so the rule rides
in the first system message, which every turn carries.
"""

from __future__ import annotations

import pytest

from app.modules.chat.prompt_constants.writing import PROSE_WRITING_HINT, WRITING_FACTS_RULE
from app.modules.turn_reading.writing_kind import writing_request_kind
from app.tests.modules.chat.test_prompt_cache_layout import _real_prompt

_COACH_DRAFT = (
    "```message\nGood afternoon Coach,\n\nI won't be able to make it to practice Friday. I have "
    "a dentist appointment I wasn't able to move.\n\nI'll be back at practice Saturday.\n\n"
    "Thank you for understanding,\nMaya\n```"
)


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
    assert WRITING_FACTS_RULE in messages[0]["content"]


@pytest.mark.asyncio
async def test_a_speech_asked_for_is_prose_with_its_hint() -> None:
    text = (
        "im best man at my boy marcus wedding in feb. can you help me write a speech, like 2 "
        "min. we met working at the warehouse"
    )
    assert writing_request_kind(text) == "prose"
    messages = await _real_prompt(text)
    assert any(PROSE_WRITING_HINT in str(message["content"]) for message in messages)


@pytest.mark.parametrize(
    "text",
    [
        "how do i write a good speech?",
        "my speech is tomorrow and im nervous",
        "write a speech recognition script in python",
        "write a speech-to-text app with whisper",
        "create a toast notification in react native",
    ],
)
def test_talk_about_a_speech_is_no_request_for_one(text: str) -> None:
    assert writing_request_kind(text) is None
