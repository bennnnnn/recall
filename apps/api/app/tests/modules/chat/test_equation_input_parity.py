"""A single equation can answer several requested values in one card."""

import pytest

from app.core.readings import begin_turn
from app.modules.chat.asks_turn import write_the_rest
from app.modules.math.reply_policy import CALCULATION_LESSON_HINT
from app.modules.math.tools.prompt import build_math_augmentation
from app.services.solving import VerifiedMathBlock
from app.services.stem.answer_fence import mark_server_answer_fences
from app.services.subjects.dispatch import read_direct_reply
from app.tests.modules.chat.test_asks_turn import _read
from app.tests.modules.chat.test_drawing_turn import _ctx, _settings


@pytest.mark.parametrize(
    ("typed", "keyboard", "answers"),
    [
        ("x^2 = 4", "$x^{2}=4$", 2),
        ("x²=7", "$x^{2}=7$", 2),
        ("x^2-5x+6=0", "$x^{2}-5x+6=0$", 2),
        ("x^3-x=0", "$x^{3}-x=0$", 3),
        ("x^4-5x^2+4=0", "$x^{4}-5x^{2}+4=0$", 4),
        ("2x+3=9", "$2x+3=9$", 1),
    ],
)
async def test_equation_lesson_matches_after_the_read(
    typed: str, keyboard: str, answers: int
) -> None:
    settings = _settings(math_tools_enabled=True)
    replies = []
    for line in (typed, keyboard):
        begin_turn()
        hint, block = await build_math_augmentation(line, settings)
        assert block and hint
        reply = await read_direct_reply(block, line, settings)
        assert reply
        read = _read(answers)
        await read
        ctx = _ctx(line, instant_reply=reply, verified_subject=block, live_read=read)
        await write_the_rest(ctx, settings)
        assert ctx.instant_reply == reply and ctx.verified_subject == block
        assert mark_server_answer_fences(reply).count("verified: true") == 1
        assert CALCULATION_LESSON_HINT not in hint
        replies.append(reply)
    assert replies[0] == replies[1]


async def test_a_result_beyond_the_verified_roots_still_goes_to_the_model() -> None:
    begin_turn()
    settings = _settings(math_tools_enabled=True)
    line = "x^2=4"
    _, block = await build_math_augmentation(line, settings)
    assert block
    reply = await read_direct_reply(block, line, settings)
    assert reply
    read = _read(3)
    await read
    ctx = _ctx(line, instant_reply=reply, verified_subject=block, live_read=read)
    await write_the_rest(ctx, settings)
    assert ctx.instant_reply is None
    assert isinstance(ctx.verified_subject, VerifiedMathBlock) and ctx.verified_subject.partial


@pytest.mark.parametrize(
    ("typed", "keyboard", "guided"),
    [
        ("sin(30)", r"$\sin(30)$", True),
        ("log(12)", r"$\log(12)$", True),
        ("log(0)", r"$\log(0)$", False),
        ("3+5", "$3+5$", False),
        ("8!+2!", "$8!+2!$", False),
        ("mean(4,9)", r"$\operatorname{mean}(4,9)$", False),
        ("C(8,3)", r"$\binom{8}{3}$", False),
    ],
)
async def test_the_solver_and_model_agree_on_when_to_teach(
    typed: str, keyboard: str, guided: bool
) -> None:
    settings = _settings(math_tools_enabled=True)
    answers = []
    for line in (typed, keyboard):
        begin_turn()
        hint, block = await build_math_augmentation(line, settings)
        assert block and block.canonical_answer and hint
        answers.append(block.canonical_answer)
        assert (CALCULATION_LESSON_HINT in hint) is guided
        reply = await read_direct_reply(block, line, settings)
        assert (reply is None) is guided
        if reply:
            assert reply.count("```answer") == 1
            assert block.canonical_answer in reply
    assert answers[0] == answers[1]


@pytest.mark.parametrize(
    ("plain", "keyboard", "row"),
    [
        ("2^4", "$2^{4}$", r"$$= 4 \times 2 \times 2$$"),
        ("(-2)^3", "$(-2)^{3}$", r"(-2) \times (-2) \times (-2)"),
        ("27^(1/3)", r"$\sqrt[3]{27}$", r"3^{3} = 27"),
        ("16^(1/4)", r"$\sqrt[4]{16}$", r"2^{4} = 16"),
        ("sqrt(81)", r"$\sqrt{81}$", r"9^{2} = 81"),
    ],
)
async def test_exact_power_and_root_lessons_are_identical(
    plain: str, keyboard: str, row: str
) -> None:
    settings = _settings(math_tools_enabled=True)
    replies = []
    for line in (plain, keyboard):
        begin_turn()
        _, block = await build_math_augmentation(line, settings)
        assert block and block.canonical_answer
        reply = await read_direct_reply(block, line, settings)
        assert reply and row in reply
        assert f"$$= {block.canonical_answer}$$" in reply
        assert mark_server_answer_fences(reply).count("verified: true") == 1
        replies.append(reply)
    assert replies[0] == replies[1]
