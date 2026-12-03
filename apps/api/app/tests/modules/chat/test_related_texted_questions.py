"""Whether a message gets follow-ups is the chip model's call, not a word rule's.

From the 590-turn live test (2026-12-03): 64 of one student's 90 everyday turns got no
follow-ups, because a question had to end in "?" or open with a question word ("hows the suns
doing this season", "visiting asu campus saturday, wheres a cheap good taco spot near there";
leo). A clause reader that widened it took news for questions (review of #2774), so the model,
which reads the reply, decides: it returns none for news, small talk and corrections.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.chat.related.model_prompts import GENERAL_SYSTEM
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
    ],
)
def test_a_texted_question_reaches_the_model(line: str) -> None:
    assert general_question(line, _REPLY)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "line",
    [
        "I just started baking sourdough bread",
        "thanks so much",
        "long day at work, did a double shift and im beat",
        "no, was 400 not 250",
        "my sister, who lives in Paris, is visiting next week",
        "ok, when I was a kid I loved this show so much",
        "got home, what a long day it was today honestly",
        "yeah and why not, let's do it tomorrow then",
        "my landlord said, can you pay early this month, and I said yes",
    ],
)
async def test_news_and_corrections_get_none_when_the_model_finds_no_question(line: str) -> None:
    with patch(
        "app.modules.chat.related.related_prompts.complete_structured", new_callable=AsyncMock
    ) as complete:
        complete.return_value = RelatedQuestions(questions=[])
        prompts = await generate_related_questions(Settings(), line, _REPLY)
    assert prompts == []
    # The general rules, which tell the model a message that asks nothing gets none.
    assert complete.await_args is not None
    assert complete.await_args.kwargs["messages"][0]["content"] == GENERAL_SYSTEM
