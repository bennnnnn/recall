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
