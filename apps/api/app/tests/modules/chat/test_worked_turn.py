"""Which turns ask for a ```worked block, and a block's way from the model to the saved reply:
laid out while it streams, then carded under its Answer heading as not checked."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.chat.prompt_constants.format import (
    LAYOUT_ONLY_FOR_A_VALUE,
    UNIVERSAL_FORMAT_BASELINE,
)
from app.modules.chat.prompt_constants.worked import (
    CHILD_HOMEWORK_NO_BLOCK,
    RESULT_CHECK_CONTRACT,
    SAID_BACK_NO_BLOCK,
    WORKED_BLOCK_CONTRACT,
)
from app.modules.chat.tool_loop.rounds import ToolRoundsOutcome
from app.modules.chat.transport.stream_paths import _apply_tool_rounds
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext
from app.modules.chat.worked.worked_render import WorkedLayout
from app.modules.chat.worked.worked_turn import (
    checks_stated_results,
    with_result_check_contract,
    with_worked_contract,
    without_worked_contract,
    worked_layout,
)
from app.services.solving import VerifiedMathBlock
from app.services.stem.answer_fence import UNCHECKED_ANSWER_MARKER, VERIFIED_ANSWER_MARKER
from app.tests.fakes import redis_mock
from app.tests.modules.chat.chat_test_support import offline_deps
from app.tests.modules.chat.test_verified_answer_card import _cards, _finalize
from app.tests.modules.chat.test_worked_block import DISPLACEMENT, POLES

DISPLACEMENT_ASK = (
    "A car moves at a speed of 20m/s for 120 seconds due East. What is the displacement of the car?"
)


@pytest.mark.parametrize(
    ("content", "subject", "law_heading"),
    [
        (DISPLACEMENT_ASK, None, False),  # a school exercise: quantities and a question
        ("A cyclist covers 12 km in 40 minutes. Find the average speed in m/s.", "physics", True),
        ("How many moles are in 36 g of water?", "chemistry", False),
        ("Solve 3x + 7 = 1 for x", "math", False),
        (
            "The distance between two electric poles measures 100 meters. What is this "
            "distance in: a. centimeter b. kilometer",
            None,
            False,
        ),
    ],
)
def test_a_calculation_nothing_verified_gets_the_block(
    content: str, subject: str | None, law_heading: bool
) -> None:
    layout = worked_layout(
        content, subject, Settings(), answered=False, lightweight=False, several_requests=False
    )
    # The subject's own notes for its working are the subject's (``test_worked_columns``).
    assert layout is not None
    assert replace(layout, subject_notes=()) == WorkedLayout(law_heading=law_heading)


@pytest.mark.parametrize(
    ("content", "subject", "flags"),
    [
        # A verified solve, an instant reply or a money card answers it.
        (DISPLACEMENT_ASK, "physics", {"answered": True}),
        ("hi 2 you", None, {"lightweight": True}),
        (DISPLACEMENT_ASK, None, {"several_requests": True}),
        # No number: an explanation, not a calculation.
        ("Why is displacement a vector?", "physics", {}),
        ("What is velocity?", None, {}),
        # Everyday messages with numbers.
        ("Remind me at 5 pm to call mom", None, {}),
        ("I have 3 meetings today, can you help me plan?", None, {}),
        # Taught: the lesson lays itself out.
        ("Teach me Ohm's law with an example: 2 A through 5 ohms", "physics", {}),
    ],
)
def test_other_turns_get_no_block(
    content: str, subject: str | None, flags: dict[str, bool]
) -> None:
    kwargs = {"answered": False, "lightweight": False, "several_requests": False, **flags}
    assert worked_layout(content, subject, Settings(), **kwargs) is None


# Live (2026-11-02): the worked contract on a message of answers to check made the model
# rework all four problems and say it could not see the answers.
_ANSWERS = "My answers: 1) 1 mol 2) 110 g 3) 4.5 x 10^23 molecules 4) 2 mol. Did I get them right?"
_FLAGS = {"answered": False, "lightweight": False, "several_requests": False}


@pytest.mark.parametrize(
    ("content", "subject"),
    [
        (_ANSWERS, "chemistry"),
        ("My answers:\n1. 4 m/s^2\n2. 12 N\nAre these right?", "physics"),
        ("I got x = 4 for 3x - 2 = 10, am I right?", "math"),
    ],
)
def test_results_to_check_get_the_check_not_the_block(content: str, subject: str) -> None:
    assert worked_layout(content, subject, Settings(), **_FLAGS) is None
    assert checks_stated_results(content, subject, answered=False, lightweight=False)


def test_a_question_beside_a_claim_keeps_its_block() -> None:
    content = "How many grams are in 0.5 mol of NaCl? I got 29.2 g, am I right?"
    assert worked_layout(content, "chemistry", Settings(), **_FLAGS) == WorkedLayout()
    assert not checks_stated_results(content, "chemistry", answered=False, lightweight=False)


@pytest.mark.parametrize(
    ("content", "subject", "flags"),
    [
        # Not a calculation turn: no subject, no exercise.
        ("My results from the 5k: 24 minutes. Is that ok?", None, {}),
        (_ANSWERS, "chemistry", {"lightweight": True}),
        # The solver checked it ("check my answer: x = 6"): its verified reply compares.
        ("check my answer: x = 6", "math", {"answered": True}),
        # A calculation to do, not results to check.
        ("How many moles are in 36 g of water?", "chemistry", {}),
    ],
)
def test_other_turns_get_no_check(
    content: str, subject: str | None, flags: dict[str, bool]
) -> None:
    kwargs = {"answered": False, "lightweight": False, **flags}
    assert not checks_stated_results(content, subject, **kwargs)


def test_the_check_contract_sits_beside_the_message() -> None:
    prompt = [{"role": "system", "content": "rules"}, {"role": "user", "content": _ANSWERS}]
    with_contract = with_result_check_contract(prompt)
    assert with_contract[-2] == {"role": "system", "content": RESULT_CHECK_CONTRACT}
    assert with_contract[-1] == {"role": "user", "content": _ANSWERS}


def test_the_setting_turns_the_block_off() -> None:
    settings = Settings(worked_layout_enabled=False)
    kwargs = {"answered": False, "lightweight": False, "several_requests": False}
    assert worked_layout(DISPLACEMENT_ASK, "physics", settings, **kwargs) is None


def test_the_contract_sits_beside_the_message_and_goes_when_a_tool_verifies() -> None:
    prompt = [{"role": "system", "content": "rules"}, {"role": "user", "content": DISPLACEMENT_ASK}]
    with_contract = with_worked_contract(prompt)
    assert with_contract[-2] == {"role": "system", "content": WORKED_BLOCK_CONTRACT}
    assert with_contract[-1]["role"] == "user"
    assert without_worked_contract(with_contract) == prompt


@pytest.mark.parametrize(
    "content",
    [
        # kebede#11 (round-2 chat test, 2026-12-06): a grade-5 sister's sum.
        "ok cool. btw my little sister has maths homework, she is grade 5. what is 3/4 + 2/3, "
        "she says 5/7 lol",
        # sofia#82: an 8-year-old's homework, "muy de mayores" after its Datos and Incógnita.
        "vale. ahora ayúdame con los deberes de Lucía: un problema dice 'Ana tiene 24 caramelos "
        "y da 3/8 a su hermano. cuántos le quedan?'",
    ],
)
def test_a_young_childs_sum_keeps_the_contract_that_says_to_talk_it_through(content: str) -> None:
    """The turn still asks for a value, so it keeps the contract; the contract tells the
    model a young child's homework is talked through in plain steps, never laid out (the
    model sees the chat and what it knows about the user; the server cannot)."""
    kwargs = {"answered": False, "lightweight": False, "several_requests": False}
    assert worked_layout(content, "math", Settings(), **kwargs) is not None
    assert CHILD_HOMEWORK_NO_BLOCK in WORKED_BLOCK_CONTRACT


def test_a_yes_or_no_on_a_stated_result_is_no_block() -> None:
    """kebede#165 "so the customer pays 2040 right" and sofia#89 "entonces serían 100 no?"
    were laid out Given to Answer again: the contract says a yes or no on a result the user
    says back is answered with the one line that shows it. A question asked with the user's
    own answer to it still keeps its block (review, #2881)."""
    assert SAID_BACK_NO_BLOCK in WORKED_BLOCK_CONTRACT


def test_the_format_baseline_keeps_the_layout_for_working_a_value_out() -> None:
    """kebede#60: a study plan after physics answers copied their Given and Required. The
    stable baseline says the layout is only for working a value out (review, #2881)."""
    assert LAYOUT_ONLY_FOR_A_VALUE in UNIVERSAL_FORMAT_BASELINE


def _ctx(worked: WorkedLayout | None, prompt: str = DISPLACEMENT_ASK) -> StreamContext:
    return StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=with_worked_contract([{"role": "user", "content": prompt}]),
        run_title=False,
        user_message_content=prompt,
        reserved_tokens=0,
        max_output_tokens=50,
        skip_memory_jobs=True,
        worked=worked,
    )


def test_a_tool_that_verifies_the_turn_withdraws_the_block() -> None:
    ctx = _ctx(WorkedLayout())
    verified = VerifiedMathBlock(
        text="unused",
        canonical_fence={"type": "answer", "content": "x = 6"},
        canonical_answer="x = 6",
    )
    _apply_tool_rounds(ctx, ToolRoundsOutcome(ctx.prompt_messages, verified, None, []))
    assert ctx.worked is None
    assert all(message["content"] != WORKED_BLOCK_CONTRACT for message in ctx.prompt_messages)


async def _streamed(
    reply: str, worked: WorkedLayout | None, *, retry: str | None = None
) -> tuple[list[str], str]:
    """The model writes ``reply`` in small chunks: what the phone was sent, and the reply
    the stream hands the finalize passes."""
    from app.modules.chat.transport.stream_accum import StreamAccum
    from app.modules.chat.transport.stream_paths import run_llm_token_stream

    replies = iter((reply,) if retry is None else (reply, retry))

    async def fake_stream(**_kwargs: object) -> AsyncIterator[str]:
        text = next(replies)
        for start in range(0, len(text), 9):
            yield text[start : start + 9]
            await asyncio.sleep(0)

    accum = StreamAccum()
    yielded: list[str] = []
    deps = offline_deps(llm={"stream_chat_completion": fake_stream})
    async for token in run_llm_token_stream(
        deps,
        redis_mock(),
        Settings(max_output_tokens=100, mcp_tool_loop_enabled=False),
        _ctx(worked),
        usage={},
        should_cancel=None,
        outcome=TurnOutcome(),
        on_reasoning=None,
        accum=accum,
    ):
        yielded.append(token)
    return yielded, accum.reply_text()


@pytest.mark.asyncio
async def test_the_phone_gets_the_worked_reply_after_finalization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    yielded, sent = await _streamed(DISPLACEMENT, WorkedLayout(law_heading=True))
    assert yielded == []
    saved = await _finalize(monkeypatch, sent, prompt=DISPLACEMENT_ASK)
    assert sent.startswith("**Given**  \n$v = 20\\,\\mathrm{m/s}$")
    assert "given:" not in sent and "```worked" not in sent
    assert "**Answer**\n\n```answer\nverified: false\n$2400\\,\\mathrm{m}$ (east)\n```" in saved
    assert VERIFIED_ANSWER_MARKER not in saved
    # Every section survives the finalize passes (the prompt-leak pass among them).
    for heading in (
        "**Given**",
        "**Required**",
        "**Solution**",
        "**Constant velocity formula**",
        "**Substitution**",
    ):
        assert heading in saved


@pytest.mark.asyncio
async def test_a_turn_without_the_block_streams_the_model_text() -> None:
    yielded, _saved = await _streamed(DISPLACEMENT, None)
    assert "".join(yielded) == DISPLACEMENT


@pytest.mark.parametrize("repair", ["worked", "malformed", "drawing_only"])
async def test_malformed_working_is_retried_once_and_never_published(repair: str) -> None:
    invalid = "```worked\nunreadable record\n```\n\n**Answer**\n\n999 J"
    replacement = {
        "worked": DISPLACEMENT,
        "malformed": invalid,
        "drawing_only": '```draw\n{"kind": "vectors"}\n```',
    }[repair]
    yielded, result = await _streamed(invalid, WorkedLayout(law_heading=True), retry=replacement)
    assert yielded == []
    assert "999" not in result
    if repair == "worked":
        assert "**Given**" in result
    else:
        assert result == "I couldn't verify the calculation from the given information."


@pytest.mark.asyncio
async def test_a_question_in_parts_saves_a_card_per_part(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.chat.worked.worked_stream import WorkedFilter

    worked = WorkedFilter(WorkedLayout())
    worked.feed(POLES)
    worked.close()
    out = await _finalize(monkeypatch, worked.text, prompt="What is 100 m in cm and km?")
    assert _cards(out) == [
        f"{UNCHECKED_ANSWER_MARKER}\nd_{{cm}} = 10000\\,\\mathrm{{cm}}",
        f"{UNCHECKED_ANSWER_MARKER}\nd_{{km}} = 0.10\\,\\mathrm{{km}}",
    ]
    assert re.search(r"\*\*Answer \(a\)\*\*\n\n```answer\n", out)


@pytest.mark.asyncio
async def test_the_model_cannot_mark_its_own_card_checked_or_unchecked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply = "**Given**  \n$x + 2 = 5$\n\n**Answer**\n\n```answer\nverified: false\nx = 3\n```"
    out = await _finalize(monkeypatch, reply, prompt="x + 2 = 5, explain each step")
    assert VERIFIED_ANSWER_MARKER not in out
    assert _cards(out) == [f"{UNCHECKED_ANSWER_MARKER}\nx = 3"]


def test_a_prompt_with_a_photo_drops_the_contract_and_keeps_the_photo() -> None:
    """A message holding a photo is a list of parts: dropping the contract beside it failed
    the turn ("cannot use 'list' as a set element"; QA chat, 2026-12-09)."""
    photo: dict[str, Any] = {
        "role": "user",
        "content": [
            {"type": "text", "text": "new worksheet ugh"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ],
    }
    messages: list[dict[str, Any]] = [
        photo,
        {"role": "system", "content": WORKED_BLOCK_CONTRACT},
        {"role": "user", "content": "ok can u try that chart again?"},
    ]
    assert without_worked_contract(messages) == [photo, messages[2]]
