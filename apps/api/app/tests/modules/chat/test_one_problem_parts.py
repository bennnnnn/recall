"""Questions about one problem are one question in parts, lettered or not.

"A rectangle has sides 3, and 4. What is the area? And what is the perimeter?" was planned
as two requests: the reply came back under two ### headings, each with its own Given and
Required, the area's answer in plain text and one card holding both values at the end. Its
lettered form, "… A. What is the area? B. what is the perimeter?", came back as one Given,
one Required naming both parts, then (a) and (b), each with its own card (owner's chat,
2026-12-14: "the first one had to do the same"). The plan now says when its parts are
questions about one problem (``TurnPlan.one_problem``): each is still solved on its own,
and the reply is one question in parts, each part's card checked and keeping its unit.
Separate requests ("explain black holes and draw a cat") keep their sections.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.core import readings
from app.core.config import Settings
from app.modules.chat.prompt_constants.multi_part import (
    MULTI_PART_MARKER,
    NO_PARTS_RECAP,
    QUESTION_IN_PARTS_NOTE,
    question_in_parts_note,
)
from app.modules.chat.prompt_constants.worked import worked_parts_note
from app.modules.chat.transport import stream_pipeline
from app.modules.chat.transport.stream_pipeline import stream_and_finalize
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.chat.turn_prep.reading import read_turn_message
from app.modules.chat.worked.worked_turn import worked_layout
from app.services.stem.answer_fence import VERIFIED_ANSWER_MARKER
from app.services.subjects.dispatch import build_subject_augmentation
from app.services.text.md_fence_scan import iter_fences
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import route_case
from app.tests.modules.chat.chat_test_support import offline_deps

pytest_plugins = ("app.tests.modules.chat.chat_test_support",)

_RECTANGLE = "A rectangle has sides 3, and 4. What is the area? And what is the perimeter?"
_SETTINGS = Settings.model_validate({})


@pytest.mark.parametrize(
    ("message", "setup", "questions"),
    [
        (
            _RECTANGLE,
            "A rectangle has sides 3, and 4.",
            ("What is the area?", "what is the perimeter?"),
        ),
        (
            "A ball is dropped from 20 m. What is its speed after 1 s? How long does it take "
            "to reach the ground?",
            "A ball is dropped from 20 m.",
            ("What is its speed after 1 s?", "How long does it take to reach the ground?"),
        ),
        (
            "A car starts from rest and accelerates at 2 m/s^2 for 5 s. How fast is it going? "
            "How far does it travel?",
            "A car starts from rest and accelerates at 2 m/s^2 for 5 s.",
            ("How fast is it going?", "How far does it travel?"),
        ),
        (
            # The clause rules keep it whole; its sentences are the questions.
            "A square has side 5 cm. What is its area? What is its perimeter?",
            "A square has side 5 cm.",
            ("What is its area?", "What is its perimeter?"),
        ),
    ],
    ids=["rectangle", "ball", "car", "square"],
)
def test_questions_about_one_setup_are_one_problem(
    message: str, setup: str, questions: tuple[str, ...]
) -> None:
    plan = plan_turn(message)

    assert plan.one_problem and not plan.several_requests
    assert plan.setup == setup
    assert plan.questions() == questions
    # Each is still solved on its own, with the setup it carries.
    assert all(part.kind == "solve" and part.text.startswith(setup) for part in plan.parts)


def test_a_question_cut_by_and_that_its_subject_reads_only_with_the_next_is_one() -> None:
    """ "How fast is it going" alone asks nothing a solve can answer: it was an open question
    of its own, and the reply two sections."""
    message = (
        "A car accelerates from rest at 2 m/s^2. How fast is it going and how far does it "
        "travel in 5 s?"
    )
    assert not plan_turn(message).multi


@pytest.mark.parametrize(
    "message",
    [
        # A question the setup's subject does not read, and no setup at all.
        "A ball is dropped from 20 m. How long does it take to fall? Why?",
        "I'm a backend dev. What's 12 squared? What's 13 squared?",
        # A question about the answer, not of its own (review of #3070).
        "A square has side 5 cm. What is its area? Why?",
        "A rectangle has sides 3 and 4. What is its area? Can you show me the steps?",
    ],
)
def test_questions_with_no_shared_problem_stay_one_request(message: str) -> None:
    assert not plan_turn(message).multi


@pytest.mark.parametrize(
    "message",
    [
        "explain black holes and draw a cat",
        "solve 2x=8 and also write me a poem",
        # A question about the problem, then one about anything else.
        "A rectangle has sides 3 and 4. What is its area? Also, what's the capital of France?",
        # Two problems, each with its own setup or none.
        "What is 15% of 80? Solve 3x - 7 = 11.",
        "A ball is dropped from 20 m. How long does it take to reach the ground? A stone is "
        "dropped from 45 m. How long does it take to reach the ground?",
        "Car A covers 150 m in 10 s. What is its speed? Car B covers 400 m in 20 s. What is "
        "its speed?",
        "A ball is dropped from 20 m. How long does it take to reach the ground? Solve x^2 - "
        "5x + 6 = 0.",
        # "and" before a solve joins only a question that leans on the problem.
        "A car accelerates from rest at 2 m/s^2. What's the weather like today and how far "
        "does it travel in 5 s?",
    ],
)
def test_separate_requests_keep_their_sections(message: str) -> None:
    plan = plan_turn(message)

    assert plan.several_requests and not plan.one_problem
    assert plan.setup == ""


@pytest.mark.asyncio
async def test_one_problem_gets_the_worked_parts_of_its_questions() -> None:
    """Nothing verified: the ```worked block letters the questions, as a lettered question's."""
    readings.begin_turn()
    await read_turn_message(_RECTANGLE, [], _SETTINGS)
    layout = worked_layout(
        _RECTANGLE,
        "math",
        _SETTINGS,
        answered=False,
        lightweight=False,
        several_requests=plan_turn(_RECTANGLE).several_requests,
    )

    assert layout is not None
    assert layout.question_parts == ("What is the area?", "what is the perimeter?")


def test_the_parts_notes_say_no_recap_of_the_parts() -> None:
    """ "Part A gives the area, part B the perimeter" closed the lettered reply and said
    nothing the cards did not."""
    for note in (
        question_in_parts_note(("What is the area?", "what is the perimeter?")),
        worked_parts_note(("What is the area", "what is the perimeter")),
    ):
        assert "(a) What is the area; (b) what is the perimeter" in note
        assert NO_PARTS_RECAP in note


@pytest.mark.asyncio
async def test_each_part_verified_keeps_its_own_card_with_its_unit() -> None:
    """Solved as one problem, the rectangle's card was "A = 12 units², P = 14 units", one card
    under the last part. Each part's block is now the turn's, with its unit."""
    plan = plan_turn(_RECTANGLE)
    found = await build_subject_augmentation(
        _RECTANGLE,
        _SETTINGS,
        parts=plan.texts(),
        parts_answer_all=True,
        parts_one_problem=plan.one_problem,
    )

    verified = found.verified
    assert verified is not None and found.direct_text is None
    assert [part.display_answer for part in verified.question_parts] == [
        "12\\ \\mathrm{units}^{2}",
        "14\\ \\mathrm{units}",
    ]
    # The model reads the problem whole, both results in it.
    assert found.prompt_block is not None and "P = 14" in found.prompt_block


def _cards(text: str) -> list[str]:
    return [
        text[fence.body_start : fence.body_end].strip()
        for fence in iter_fences(text)
        if fence.closed and fence.lang == "answer"
    ]


async def _saved(ctx: Any, fake_redis: Any, reply: str) -> str:
    saved: dict[str, str] = {}

    async def capture(*_args: Any, assistant_text: str, **_kwargs: Any) -> None:
        saved["text"] = assistant_text

    async def stream(**_kwargs: Any) -> Any:
        yield reply

    outcome = TurnOutcome()
    with (
        patch.object(stream_pipeline, "finalize_stream_turn_db", side_effect=capture),
        patch("app.repositories.users.get_by_id", AsyncMock(return_value=None)),
        patch("app.gateways.litellm_gateway.stream_chat_completion", stream),
    ):
        async for _token in stream_and_finalize(
            offline_deps(),
            fake_redis,
            Settings(max_output_tokens=100, mcp_tool_loop_enabled=False),
            replace(ctx, skip_memory_jobs=True),
            should_cancel=None,
            outcome=outcome,
        ):
            pass
        if outcome.finalize_db_task is not None:
            await outcome.finalize_db_task
    return saved["text"]


_REPLY_IN_PARTS = (
    "**Given**  \n$a = 3$  \n$b = 4$\n\n**Required**  \n(a) $A$ (area)  \n(b) $P$ (perimeter)"
    "\n\n**Solution**\n\n**(a) Area**\n\n**Rectangle area formula**  \n$A = a \\times b$\n\n"
    "**Substitution**  \n$A = 3 \\times 4$  \n$A = 12$\n\n**Answer (a)**\n\n"
    "$A = 12\\ \\mathrm{units}^2$\n\n---\n\n**(b) Perimeter**\n\n"
    "**Rectangle perimeter formula**  \n$P = 2(a + b)$\n\n**Substitution**  \n"
    "$P = 2(3 + 4)$  \n$P = 14$\n\n**Answer (b)**\n\n$P = 14\\ \\mathrm{units}$\n"
)


@pytest.mark.asyncio
async def test_the_reply_is_one_question_in_parts_each_part_carded(
    fake_redis: Any, stream_offline_io: Any
) -> None:
    route = await route_case(Case("parts", "parts", _RECTANGLE, Expect(), ""))
    ctx = route.context
    prompt = "\n".join(str(message.get("content")) for message in ctx.prompt_messages)

    # No section per request: the note names the parts of one question.
    assert MULTI_PART_MARKER not in prompt
    assert QUESTION_IN_PARTS_NOTE in prompt
    assert not route.instant_text

    saved = await _saved(ctx, fake_redis, _REPLY_IN_PARTS)

    cards = _cards(saved)
    assert [re.sub(r"\s", "", card.removeprefix(VERIFIED_ANSWER_MARKER)) for card in cards] == [
        "12\\\\mathrm{units}^{2}",
        "14\\\\mathrm{units}",
    ], saved
    assert all(card.startswith(VERIFIED_ANSWER_MARKER) for card in cards)
    assert saved.count("**Given**") == 1
    assert "###" not in saved


def test_a_card_of_several_values_lands_by_part_only_where_each_part_states_it() -> None:
    """ "A = 12, P = 14" on "(a) What is the perimeter? (b) What is the area?" carded the area
    under (a): a value lands under a part only when that part states it (review of #3070)."""
    from app.modules.math.fence import _values_by_part

    card = "A = 12\\ \\mathrm{units}^{2},\\quad P = 14\\ \\mathrm{units}"
    in_order = "**(a) Area**\n\n**Answer (a)**\n\n$A = 12$\n\n**(b) Perimeter**\n\n**Answer (b)**\n\n$P = 14$\n"
    reversed_order = in_order.replace("$A = 12$", "@").replace("$P = 14$", "$A = 12$")
    reversed_order = reversed_order.replace("@", "$P = 14$")

    landed = _values_by_part(in_order, card) or ""
    assert _cards(landed) == [
        "verified: true\nA = 12\\ \\mathrm{units}^{2}",
        "verified: true\nP = 14\\ \\mathrm{units}",
    ]
    assert _values_by_part(reversed_order, card) is None


@pytest.mark.asyncio
async def test_a_reply_in_one_answer_keeps_a_checked_card_of_every_part(
    fake_redis: Any, stream_offline_io: Any
) -> None:
    """The model left the parts note and answered in one sentence: every part's checked value
    goes in one card, where the turn had saved none (review of #3070)."""
    route = await route_case(Case("parts", "parts", _RECTANGLE, Expect(), ""))
    reply = "**Answer**\n\nThe area is 12 units² and the perimeter is 14 units."

    saved = await _saved(route.context, fake_redis, reply)

    cards = _cards(saved)
    assert len(cards) == 1 and cards[0].startswith(VERIFIED_ANSWER_MARKER), saved
    assert "12" in cards[0] and "14" in cards[0]


@pytest.mark.asyncio
async def test_a_part_answering_another_value_gets_no_card_claiming_either(
    fake_redis: Any, stream_offline_io: Any
) -> None:
    """The perimeter under the area's heading, its value only in its own card: no checked
    12 units² is stamped over it (review of #3070)."""
    route = await route_case(Case("parts", "parts", _RECTANGLE, Expect(), ""))
    reply = (
        "**(a) Perimeter**\n\n**Answer (a)**\n\n```answer\nP = 14\n```\n\n"
        "**(b) Area**\n\n**Answer (b)**\n\n```answer\nA = 12\n```\n"
    )

    saved = await _saved(route.context, fake_redis, reply)

    assert not any(card.startswith(VERIFIED_ANSWER_MARKER) for card in _cards(saved)), saved


def test_one_problem_gets_no_request_hairlines() -> None:
    """One problem's questions are no separate requests: no rule between their parts."""
    from types import SimpleNamespace

    from app.modules.chat.finalize.finalize_parts import divide_request_sections

    text = "### Area\n\n12\n\n### Perimeter\n\n14"
    state = SimpleNamespace(
        settings=_SETTINGS, ctx=SimpleNamespace(user_message_content=_RECTANGLE), text=text
    )
    assert divide_request_sections(state) == text  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_the_read_gives_one_problem_the_worked_layout() -> None:
    """A calculation the readers missed, asked as one problem's questions, gets the worked
    layout the read gives a lettered question; separate requests would get none."""
    from app.modules.chat.decision.decided_turn import decide_from_the_read
    from app.tests.modules.chat.test_decided_turn import _read, _turn

    message = "A rectangle has sides 3 cm and 4 cm. What is the area? And what is the perimeter?"
    ctx = _turn(message, _read("maths", False, work=True))

    await decide_from_the_read(ctx, _SETTINGS)

    assert ctx.worked is not None
