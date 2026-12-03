"""A texted question gets follow-ups; news gets none, by a light gate and the model's read.

From the 590-turn live test (2026-12-03): 64 of one student's 90 everyday turns got no
follow-ups, because a question had to end in "?" or open with a question word ("hows the suns
doing this season", "visiting asu campus saturday, wheres a cheap good taco spot near there";
leo). A light gate now also takes a question word after an opener, and the chip model first
says whether the message asks anything at all (``RelatedQuestions.asks``): on 60 news, update
and correction turns it left 3 with chips, on 40 real questions 27 (main: 5 reached it).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.chat.related.related_prompts import RelatedQuestions, generate_related_questions
from app.modules.chat.related.related_questions import general_question

_REPLY = "A full answer with the details. " * 12
_CHIPS = [
    "What should we do in Paris?",
    "Which Paris museums are free?",
    "What are good day trips from Paris?",
    "Where should we eat in Paris?",
    "How do we get around Paris?",
]


@pytest.mark.parametrize(
    "line",
    [
        "hows the suns doing this season",
        "visiting asu campus saturday, wheres a cheap good taco spot near there",
        "ok cool. random but whats a cheap dinner i can make w rice eggs and frozen veggies",
        "random but i make trap beats in fl studio, what producers should i study",
    ],
)
def test_a_texted_question_reaches_the_model(line: str) -> None:
    assert general_question(line, _REPLY)


@pytest.mark.parametrize(
    "line",
    [
        "I just started baking sourdough bread",
        "Set my reply style to short",
        "long day at work, did a double shift and im beat",
        "watched the game with my dad, best night ever",
        "finally got the job. will start monday",
        "no, was 400 not 250",
        "actually, list price was 300k",
    ],
)
def test_news_with_no_question_in_it_makes_no_call(line: str) -> None:
    assert not general_question(line, _REPLY)


async def _chips(line: str, *, asks: bool) -> list[str]:
    with patch(
        "app.modules.chat.related.related_prompts.complete_structured", new_callable=AsyncMock
    ) as complete:
        complete.return_value = RelatedQuestions(asks=asks, questions=_CHIPS)
        return await generate_related_questions(Settings(), line, _REPLY)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "line",
    [
        "my sister, who lives in Paris, is visiting next week",
        "ok, when I was a kid I loved this show so much",
        "got home, what a long day it was today honestly",
        "yeah and why not, let's do it tomorrow then",
        "my landlord said, can you pay early this month, and I said yes",
    ],
)
async def test_news_the_gate_passes_gets_none_when_the_model_reads_no_ask(line: str) -> None:
    # The model's questions are dropped when it says the message asks nothing...
    assert await _chips(line, asks=False) == []


@pytest.mark.asyncio
async def test_the_same_questions_show_when_the_model_reads_an_ask() -> None:
    # ...and shown when it says it asks: the field is what decides.
    line = "my sister is visiting paris next week, what should we do there"
    assert len(await _chips(line, asks=True)) == 3
