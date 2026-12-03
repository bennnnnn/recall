"""A texted question gets follow-ups; the questions are capitalised, new and fit the user.

From the 590-turn live test (2026-12-03): 64 of one student's 90 everyday turns got no
follow-ups, because a question had to end in "?" or open with a question word ("hows the suns
doing this season", "visiting asu campus saturday, wheres a cheap good taco spot near there";
leo). Chips came back as "Can i pay for both at once?" (daniel#22), asked what the reply had
just answered (maya#10), and suggested pandas after "no pandas" (leo#46).
"""

from __future__ import annotations

import pytest

from app.modules.chat.related.related_questions import general_question

_REPLY = "A full answer with the details. " * 12


@pytest.mark.parametrize(
    "line",
    [
        "hows the suns doing this season",
        "visiting asu campus saturday, wheres a cheap good taco spot near there",
        "ok cool. random but whats a cheap dinner i can make w rice eggs and frozen veggies",
        "random but i make trap beats in fl studio, what producers should i study",
        "make it a lil more firm. isnt AC like legally required in arizona",
        "ok anyway can u make me a workout plan. i play pickup ball like 2x a week",
    ],
)
def test_a_texted_question_gets_follow_ups(line: str) -> None:
    assert general_question(line, _REPLY)


@pytest.mark.parametrize(
    "line",
    [
        "I just started baking sourdough bread",
        "phoenix obv lol i live in phoenix",
        "also i only told him 2 days ago not last week",
        "nah its fixed lol",
        # News and corrections with a question-like word after an opener (review of #2774).
        "long day at work, did a double shift and im beat",
        "watched the game with my dad, best night ever",
        "finally got the job. will start monday",
        "no, was 400 not 250",
        "actually, list price was 300k",
        "the bus was late so did not make it to class",
        "she said 'are you coming?' and i said no",
    ],
)
def test_news_and_corrections_still_get_none(line: str) -> None:
    assert not general_question(line, _REPLY)
