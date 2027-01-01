"""Calculator expressions travel through the real chat reader and card verifier."""

import pytest

from app.core.config import Settings
from app.modules.math.fence import validate_math_fences
from app.services.solving import VerifiedMathBlock
from app.services.subjects.dispatch import (
    build_subject_augmentation,
    maybe_direct_subject_reply,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("call", "value"),
    [
        ("mean(4,9)", "6.50"),
        ("mean(3,4,5,8)", "5"),
        ("median(9,1,3)", "3"),
        ("median(5,1,8,4)", "4.50"),
        ("sum(-2,0,4)", "2"),
        ("min(3,-2,3)", "-2"),
        ("max(4,4,3)", "4"),
        ("count(5,5,5)", "3"),
        ("variance(2,4,4,4,5,5,7,9)", "4"),
        ("stdev(2,4,4,4,5,5,7,9)", "2"),
        ("mean(1,1,2)", r"\frac{4}{3} \approx 1.33"),
        ("mean(0.1,0.2)", "0.15"),
        ("sum(1+2,3)", "6"),
    ],
)
async def test_list_key_uses_the_same_display_lesson_as_counting(call: str, value: str) -> None:
    fn, args = call.split("(")
    question = rf"$\operatorname{{{fn}}}({args}$"
    settings = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)
    verified = (await build_subject_augmentation(question, settings)).verified
    assert isinstance(verified, VerifiedMathBlock)
    reply = maybe_direct_subject_reply(verified, question)
    assert reply and reply.startswith("**Using the ")
    text = validate_math_fences(reply, verified=verified)
    assert text.count("```answer") == 1
    assert text.index("Substitute") < text.index("**Simplify**") < text.index("```answer")
    assert f"$$= {value}$$\n\n```answer\nverified: true\n{value}\n```" in text
    assert "Final answer" not in text
    if fn in {"min", "max"}:
        assert rf"\{fn}({args}=x_" in text.replace(" ", "")
    if call == "mean(4,9)":
        assert r"\frac{\sum" in text
        assert text.count(r"\frac{4 + 9}{2}") == 1
        assert r"$$= \frac{13}{2}$$" in text

    if call == "mean(1,1,2)":
        assert text.split("```answer")[0].count(r"\frac{4}{3}") == 1


@pytest.mark.parametrize(
    "question",
    [
        "mean(2,)",
        "sum(1,2)+5",
        "mean(1/0,2)",
        "mean(2e-3+5,4)",
        "mean(2e999999999,4)",
        "mean(x,3)",
        "median(1,,2)",
        "mean([1;3})",
        "mean([1;;3])",
        "mean([1,3];[4,6])",
        "min(2,3) + max(3,4)",
        "count(" + ",".join(["1"] * 33) + ")",
    ],
)
def test_no_partial_verification_for_unreadable_or_incomplete_calls(question: str) -> None:
    from app.modules.math.tools.block import _build_verified_block
    from app.modules.math.tools.extract import extract_math_intent

    intent = extract_math_intent(question)
    if intent is not None:
        assert _build_verified_block(intent, Settings()) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("question", [r"$\sin(30)$", r"$\sqrt{7}$", r"$\frac{d}{dx}x^{3}$"])
async def test_keyboard_teaches_around_the_solver_when_a_card_needs_work(question: str) -> None:
    from app.modules.math.reply_policy import CALCULATION_LESSON_HINT
    from app.modules.math.tools.prompt import build_math_augmentation

    settings = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)
    hint, verified = await build_math_augmentation(question, settings)
    assert verified and verified.canonical_answer
    assert hint and CALCULATION_LESSON_HINT in hint
    assert maybe_direct_subject_reply(verified, question) is None


@pytest.mark.asyncio
async def test_maximum_list_counts_repeated_observations() -> None:
    question = "count(" + ",".join(["1"] * 32) + ")"
    result = await build_subject_augmentation(question, Settings(math_llm_extract_enabled=False))
    assert result.verified and result.verified.canonical_answer == "32"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("call", "value"),
    [
        ("mean([1,3])", "2"),
        ("mean(1;3)", "2"),
        ("sum({-1;2;3})", "4"),
        ("median((8,2,3))", "3"),
        ("sum((1+2);(3+4))", "10"),
        ("mean(5.,6.)", "5.50"),
        ("mean(1e-3,3e-3)", "0.00200"),
        ("median(3.5E+1,2e1,0)", "20"),
        ("variance(-2e0,+2e0)", "4"),
        ("stdev(.5e1,1e1)", "2.50"),
    ],
)
async def test_numeric_list_literals_keep_the_checked_lesson(call: str, value: str) -> None:
    settings = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)
    verified = (await build_subject_augmentation(call, settings)).verified
    assert isinstance(verified, VerifiedMathBlock)
    assert verified.canonical_answer == value
    reply = maybe_direct_subject_reply(verified, call)
    assert reply and f"$$= {value}$$" in reply


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("n", "value"), [(0, "1"), (1, "1"), (4, "24"), (5, "120"), (11, "39916800")]
)
async def test_factorial_shares_the_counting_lesson(n: int, value: str) -> None:
    question = f"${n}!$"
    settings = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)
    block = (await build_subject_augmentation(question, settings)).verified
    assert isinstance(block, VerifiedMathBlock)
    reply = maybe_direct_subject_reply(block, question)
    plain = f"{n}!"
    typed = (await build_subject_augmentation(plain, settings)).verified
    assert isinstance(typed, VerifiedMathBlock)
    assert reply == maybe_direct_subject_reply(typed, plain)
    assert reply and "Substitute" in reply and f"${n}! = " in reply
    assert reply.count("```answer") == 1
    assert f"= {value}$$\n\n```answer\n{value}\n```" in reply
    shown = validate_math_fences(reply, verified=block)
    assert f"```answer\nverified: true\n{value}\n```" in shown
