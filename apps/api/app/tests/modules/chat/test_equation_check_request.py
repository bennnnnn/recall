"""A worked substitution is part of the same result, even when the read counts two."""

from dataclasses import replace

import pytest

from app.core.readings import begin_turn, read_off_loop
from app.modules.chat.asks_turn import write_the_rest
from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.math.match.chatter import question_after_chat
from app.modules.math.tools.prompt import build_math_augmentation
from app.services.solving import VerifiedMathBlock
from app.services.stem.answer_fence import mark_server_answer_fences
from app.services.subjects.dispatch import read_direct_reply
from app.services.subjects.registry import equation_check_request
from app.tests.modules.chat.test_asks_turn import _read
from app.tests.modules.chat.test_drawing_turn import _ctx, _settings


@pytest.mark.parametrize(
    ("line", "answer", "substitution"),
    [
        (
            "Solve the system x+y=5 and 2x+2y=12. Check your answer.",
            r"\text{no solution}",
            r"0 \ne 2",
        ),
        ("Switch topics. Solve 5x + 3 = 28 and check x.", "x = 5", r"5 \left(5\right) + 3 = 28"),
        ("Solve 5x + 3 = 28 and check the solution.", "x = 5", "28 = 28"),
        ("Solve -2x=-14 and check it in the original equation.", "x = 7", "-14 = -14"),
        ("Solve and verify 2x + 4 = 10", "x = 3", "10 = 10"),
        ("Solve for y: 2y-1=9, then check your answer.", "y = 5", "9 = 9"),
        ("Solve 3(t - 2) = 15. Verify your answer by substitution.", "t = 7", "15 = 15"),
        (
            "Solve x² - 5x + 6 = 0 and verify both roots.",
            r"x = 2 \text{ or } x = 3",
            r"\text{For } x = 3:",
        ),
        ("2x + 5 = 19 and verify it by plugging it back in.", "x = 7", "19 = 19"),
        ("Solve 2x+4=10 and check, please", "x = 3", "10 = 10"),
        ("Solve 2x+4=10 and check it for me", "x = 3", "10 = 10"),
        ("Solve 3x=9 for x and check.", "x = 3", "9 = 9"),
        ("Solve 3x=9 for x, then verify your answer too, thanks!", "x = 3", "9 = 9"),
    ],
)
async def test_one_equation_and_its_check_survive_a_two_result_read(
    line: str, answer: str, substitution: str
) -> None:
    begin_turn()
    settings = _settings(math_tools_enabled=True)
    plan = await read_off_loop(plan_turn, line, timeout=5)
    assert plan and not plan.multi
    _, block = await build_math_augmentation(line, settings)
    assert block and block.check_latex and block.canonical_answer == answer
    reply = await read_direct_reply(block, line, settings)
    assert reply and reply.count("**Check**") == 1
    assert reply.index("\n```\n") < reply.index("**Check**") < reply.index(substitution)
    if "both roots" in line:
        assert (
            reply.index("**Check**")
            < reply.index(r"\text{For } x = 2:")
            < reply.index(substitution)
        )
        assert reply.index(substitution) < reply.index("quadratic formula")
    read = _read(2)
    await read
    ctx = _ctx(line, instant_reply=reply, verified_subject=block, live_read=read)
    await write_the_rest(ctx, settings)
    assert ctx.instant_reply == reply and ctx.verified_subject == block and not block.partial
    assert mark_server_answer_fences(reply).count("verified: true") == 1
    assert not await read_direct_reply(replace(block, check_latex=None), line, settings)


@pytest.mark.parametrize(
    "line",
    [
        "Solve 5x+3=28 and check y.",
        "Solve 5x+3=28 and check whether x is even.",
        "Solve 5x+3=28 and check my answer.",
        "Solve 5x+3=28 and check x = 7.",
        "Solve 5x+3=28 and check x, then explain photosynthesis.",
        "Tell me a joke. Solve 5x+3=28 and check x.",
        "Solve 5x+3=28 and check x squared.",
        "Don't solve 5x + 3 = 28, just check x.",
        "Hint only. Solve 5x + 3 = 28 and check x.",
        "Solve x+y=4 and check x.",
        "Solve x^2=9 and check the larger root.",
        "Solve x^2=9 without checking.",
        "Solve x^2=9 and check, but use only negative values.",
        "Solve x=1 and y=2 and check both solutions.",
    ],
)
def test_only_a_complete_equation_and_its_check_are_one_lesson(line: str) -> None:
    assert not equation_check_request(line)


@pytest.mark.parametrize(
    "question",
    [
        "Solve 5x+3=28 and check y.",
        "Solve 3x+7=19 and check x^2.",
        "Solve 2x=6, then check it. What is 3+5?",
        "Solve 2x=8 and check θ.",
        "Solve 3x=9 for x and check y.",
    ],
)
async def test_a_substitution_cannot_claim_a_different_task(question: str) -> None:
    begin_turn()
    settings = _settings(math_tools_enabled=True)
    _, block = await build_math_augmentation(question, settings)
    assert block and not await read_direct_reply(block, question, settings)
    read = _read(2)
    await read
    ctx = _ctx(question, instant_reply=None, verified_subject=block, live_read=read)
    await write_the_rest(ctx, settings)
    assert isinstance(ctx.verified_subject, VerifiedMathBlock) and ctx.verified_subject.partial


@pytest.mark.parametrize(
    ("line", "read"),
    [
        ("Solve 3x=9 for y and check.", False),
        ("Solve 2x=8 and check 4x.", False),
        # Words alone name no other value: the leftover-word guard reads them.
        ("Solve 2x=8 and check, cheers mate", None),
        ("Solve 2x=8 and show a check", None),
    ],
)
def test_a_remainder_is_another_task_only_when_it_names_a_value(line: str, read: object) -> None:
    assert equation_check_request(line) is read


def test_chat_openers_cannot_consume_the_start_of_an_instruction() -> None:
    assert question_after_chat("Solve 2y=10") is None
    assert question_after_chat("OK, so solve 2y=10") == "solve 2y=10"
    assert question_after_chat("Something else. Solve 2y=10") == "Solve 2y=10"
