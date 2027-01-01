"""Validate streamed questions against conversation context and memory settings."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

from app.core.config import Settings
from app.modules.chat.related import related_prompts
from app.modules.chat.related.model_prompts import RelatedQuestions
from app.modules.chat.related.related_prompts import (
    _related_prompts_event,
    validated_questions,
)


async def test_a_loan_follow_up_keeps_related_questions() -> None:
    """Jordan #8: "What interest rate did you use?" under a reply after the one that
    gave the 7.5% rate and the 48-month term."""
    prior: list[dict[str, Any]] = [
        {"role": "user", "content": "car is 9000, i put 2k down, how much a month"},
        {"role": "assistant", "content": "At 7.5% over 48 months the payment is $169.25."},
    ]
    question = "wait that total paid thing doesnt make sense, 8124 includes the 2k down??"
    reply = (
        "You're right to question it: the $8,124.11 total paid back on the loan did not "
        "include the $2,000 down payment. The loan's interest is $1,124.11, so the car costs "
        "$10,124.11 in all, which is the loan paid back plus the down payment. " * 3
    )
    result = RelatedQuestions(
        practice=False,
        asks=True,
        questions=[
            "Can I pay off the loan early?",
            "What if I put $3,000 down?",
            "Does a bigger down payment lower the interest?",
        ],
    )
    prompts = await validated_questions(Settings(), question, reply, prior, result=result)

    assert prompts == [
        "Can I pay off the loan early?",
        "What if I put $3,000 down?",
        "Does a bigger down payment lower the interest?",
    ]


async def test_a_line_asking_what_recall_knows_about_the_user_gets_no_chips(fake_redis) -> None:
    """Kebede #29: under "what do u know about me" the chips asked "Who are my best
    friends?". The turn's self read says the line asks about the user; no phrase does."""
    reply = "You're in grade 11 in Bahir Dar, and you're 17. You're an Arsenal fan. " * 6
    result = RelatedQuestions(practice=False, questions=["Who are my best friends?"])
    with (
        patch.object(related_prompts, "asks_about_self", new=AsyncMock(return_value=True)),
    ):
        event = await _related_prompts_event(
            fake_redis,
            Settings(),
            message_id="m1",
            question="what do u know about me",
            answer=reply,
            result=result,
        )

    assert event is None
