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
from app.modules.chat.related import related_prompts
from app.modules.chat.related.related_prompts import RelatedQuestions, generate_related_questions
from app.modules.chat.related.related_questions import general_question

_REPLY = "A full answer with the details. " * 12


@pytest.mark.parametrize(
    "line",
    [
        "hows the suns doing this season",
        "visiting asu campus saturday, wheres a cheap good taco spot near there",
        "ok cool. random but whats a cheap dinner i can make w rice eggs and frozen veggies",
        "random but i make trap beats in fl studio, what producers should i study",
        # An opener of a word or two before the ask (live chat, 2026-12-08).
        "actually can u quickly go over the main stages of cellular respiration",
        "hey could you explain osmosis real quick",
        "go over the main stages of cellular respiration",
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
        # A question word a word or two in is as often news (review of #2950).
        "thats why i quit my job last year",
        "i know what i want for my birthday now",
        "guess who got promoted at work today",
        "this is how my grandma made her bread",
        # An ask verb after a word that is no opener is a statement (review of #2950).
        "you make me so happy honestly",
        "they tell me i look like my dad",
        "my friends help me study every night",
        "i'll go over the notes tonight",
        "doctors recommend eight hours of sleep",
    ],
)
def test_news_with_no_question_in_it_makes_no_call(line: str) -> None:
    assert not general_question(line, _REPLY)


async def _chips(line: str, chips: list[str], *, asks: bool) -> list[str]:
    with patch.object(related_prompts, "complete_structured", new_callable=AsyncMock) as complete:
        complete.return_value = RelatedQuestions(asks=asks, questions=chips)
        return await generate_related_questions(Settings(), line, _REPLY)


# Each line with chips on its own topic, so the topic check keeps them and only ``asks``
# decides: with asks=True all five show three (the last test), with asks=False none.
_ON_TOPIC = {
    "my sister, who lives in Paris, is visiting next week": [
        "What should my sister see in Paris?",
        "Which Paris museums are free?",
        "Where should we eat with my sister?",
    ],
    "ok, when I was a kid I loved this show so much": [
        "Is the show streaming anywhere now?",
        "Did the show ever get a reboot?",
        "Who made the show I loved as a kid?",
    ],
    "got home, what a long day it was today honestly": [
        "How do I unwind after a long day?",
        "What should I eat when I get home tired?",
        "Why do I feel so drained today?",
    ],
    "yeah and why not, let's do it tomorrow then": [
        "What time should we do it tomorrow?",
        "What should I bring tomorrow?",
        "Is tomorrow's weather good for it?",
    ],
    "my landlord said, can you pay early this month, and I said yes": [
        "Can my landlord ask me to pay early?",
        "Should I pay my landlord early every month?",
        "What if my landlord asks again next month?",
    ],
}


@pytest.mark.asyncio
@pytest.mark.parametrize("line", list(_ON_TOPIC))
async def test_news_the_gate_passes_gets_none_when_the_model_reads_no_ask(line: str) -> None:
    assert await _chips(line, _ON_TOPIC[line], asks=False) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("line", list(_ON_TOPIC))
async def test_the_same_chips_show_when_the_model_reads_an_ask(line: str) -> None:
    # The field is what decides: the same questions, kept by every other check.
    assert len(await _chips(line, _ON_TOPIC[line], asks=True)) == 3


@pytest.mark.parametrize(
    "line", ["entonces ¿cuál es mejor para mí", "so which one is better for me？"]
)
def test_a_spanish_or_full_width_question_mark_counts(line: str) -> None:
    assert general_question(line, _REPLY)
