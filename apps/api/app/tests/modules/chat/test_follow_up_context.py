"""What the chip model reads, and the lines that get no chips (round 2, 2026-12-06).

About half of 160 chip sets held a chip the reply had just answered ("When does the match
start?" under its kickoff time), asked what an earlier reply gave ("What interest rate did
you use?"), or asked the assistant about the user's own life under a list of what it knows
("Who are my best friends?").
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

from app.core.config import Settings
from app.modules.chat.related import related_prompts
from app.modules.chat.related.related_prompts import (
    RelatedQuestions,
    _earlier_replies,
    _related_prompts_event,
    generate_related_questions,
)
from app.modules.chat.related.related_questions import reply_said

_LESSON = (
    "Projectile motion is two motions sharing one clock. " * 20
    + "## The Formulas That Matter\n- Vertical: $v = u_y - gt$\n"
    + '```graph\n{"type": "function", "points": [[0, 0], [1, 1]]}\n```\n'
    + '```sources\n[{"title": "BBC", "url": "https://bbc.co.uk"}]\n```\n'
    + "Practise with a ball at 20 m/s."
)


def test_the_chip_model_reads_the_whole_reply_without_its_pictures_or_sources() -> None:
    """Kebede #6: the vertical formulas sat past the first 800 characters, and two chips
    asked for them."""
    said = reply_said(_LESSON)
    assert "The Formulas That Matter" in said
    assert "Practise with a ball at 20 m/s." in said
    assert "points" not in said
    assert "bbc.co.uk" not in said


async def test_the_chip_model_reads_the_earlier_replies_and_lists_what_they_told() -> None:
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
    with patch.object(related_prompts, "complete_structured", new_callable=AsyncMock) as complete:
        complete.return_value = RelatedQuestions(
            asks=True,
            told=["7.5% rate", "48 months", "$8,124.11 total"],
            questions=[
                "Can I pay off the loan early?",
                "What if I put $3,000 down?",
                "Does a bigger down payment lower the interest?",
            ],
        )
        prompts = await generate_related_questions(Settings(), question, reply, prior)

    assert prompts == [
        "Can I pay off the loan early?",
        "What if I put $3,000 down?",
        "Does a bigger down payment lower the interest?",
    ]
    call = complete.await_args
    assert call is not None
    sent = call.kwargs["messages"][-1]["content"]
    assert "At 7.5% over 48 months" in sent


async def test_a_line_asking_what_recall_knows_about_the_user_gets_no_chips(fake_redis) -> None:
    """Kebede #29: under "what do u know about me" the chips asked "Who are my best
    friends?". The turn's self read says the line asks about the user; no phrase does."""
    reply = "You're in grade 11 in Bahir Dar, and you're 17. You're an Arsenal fan. " * 6
    with (
        patch.object(related_prompts, "asks_about_self", new=AsyncMock(return_value=True)),
        patch.object(related_prompts, "complete_structured", new_callable=AsyncMock) as complete,
    ):
        event = await _related_prompts_event(
            fake_redis,
            Settings(),
            message_id="m1",
            question="what do u know about me",
            answer=reply,
        )

    assert event is None
    complete.assert_not_awaited()


def test_the_chip_model_reads_the_last_two_replies_newest_first_and_cut() -> None:
    """Jordan #8: the reply before held the rate and the term the chips asked for."""
    prior = [
        {"role": "assistant", "content": "The oldest reply."},
        {"role": "user", "content": "And then?"},
        {"role": "assistant", "content": "The middle reply."},
        {"role": "assistant", "content": "The newest reply. " + "Rate 6%. " * 200},
    ]
    lines = _earlier_replies(prior).splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("- The newest reply.")
    assert len(lines[0]) < 700
    assert lines[1] == "- The middle reply."


def test_the_questions_are_the_schema_s_first_list() -> None:
    """Review round 2: a bare array the model returns fills the first list field, so it
    must be the questions, never the told list."""
    lists = [name for name in RelatedQuestions.model_fields if name in {"questions", "told"}]
    assert lists == ["questions", "told"]
