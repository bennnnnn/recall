"""A direct reply writes its working above the answer card, which holds the answer alone."""

from __future__ import annotations

import pytest

from app.modules.math.tools.direct_working import typeset_working, working_above_card


def test_a_reply_that_was_only_its_card_shows_the_working_above_it() -> None:
    reply = "```answer\n1 ÷ 2 + 1 ÷ 4 = \\frac{3}{4}\n```\n"
    assert working_above_card(reply, "What if it was 1/2 + 1/4?") == (
        "$\\frac{1}{2} + \\frac{1}{4} = \\frac{3}{4}$\n\n```answer\n\\frac{3}{4}\n```\n"
    )


def test_the_working_is_its_own_paragraph_after_text_above_the_card() -> None:
    reply = "4 rows of 4 strawberries make 16 strawberries.\n```answer\n4 × 4 = 16\n```\n"
    assert working_above_card(reply, "what is 4 x 4") == (
        "4 rows of 4 strawberries make 16 strawberries.\n\n$4 \\times 4 = 16$\n\n```answer\n16\n```\n"
    )


def test_a_card_header_stays_with_the_card() -> None:
    reply = "```answer\nverified: true\n5! = 5 × 4 × 3 × 2 × 1 = 120\n```"
    assert working_above_card(reply, "5!") == (
        "$5! = 5 \\times 4 \\times 3 \\times 2 \\times 1 = 120$\n\n```answer\nverified: true\n120\n```"
    )


@pytest.mark.parametrize(
    "reply", ["```answer\nx = 1\n```\n", "**Answer**\n```answer\n\\frac{5}{6}\n```\n", "No card."]
)
def test_a_reply_without_working_is_unchanged(reply: str) -> None:
    assert working_above_card(reply, "solve 2x + 3 = 5") == reply


@pytest.mark.parametrize(
    ("working", "user_text", "typeset"),
    [
        ("1 ÷ 2 + 1 ÷ 3", "1/2 + 1/3", "\\frac{1}{2} + \\frac{1}{3}"),
        ("1 ÷ 2 + 1 ÷ 4", "What if it was 1 / 2 + 1/4?", "\\frac{1}{2} + \\frac{1}{4}"),
        # The user divided: the sign stays, misspelt or not.
        ("12 ÷ 4", "12 ÷ 4", "12 \\div 4"),
        ("12 ÷ 4", "12 divided by 4", "12 \\div 4"),
        ("59595 ÷ 54", "59595 devided by 54", "59595 \\div 54"),
        # A chain of divisions is not a fraction.
        ("12 ÷ 3 ÷ 2", "12/3/2", "12 \\div 3 \\div 2"),
        ("1.5 ÷ 3", "1.5/3", "1.5 \\div 3"),
        ("8 − 8 · 2", "8-8*2", "8 - 8 \\cdot 2"),
    ],
)
def test_typeset_working(working: str, user_text: str, typeset: str) -> None:
    assert typeset_working(working, user_text) == typeset


def test_approximation_and_every_part_keep_the_last_step() -> None:
    reply = "```answer\nverified: true\n3 × 4 = 12\n```\n\n```answer\nverified: false\n2 ÷ 3 \\approx 0.667\n```"
    shown = working_above_card(reply, "")
    assert "$3 \\times 4 = 12$\n\n```answer\nverified: true\n12\n```" in shown
    assert "$2 \\div 3 \\approx 0.667$\n\n```answer\nverified: false\n\\approx 0.667\n```" in shown
    assert working_above_card(shown, "") == shown


@pytest.mark.parametrize(
    "question",
    [
        "if f(x) = sqrt(x) + sqrt(x+1) + sqrt(x+2), find f(1/12345)",
        "find the derivative of sin(x) + cos(x) + tan(x) at x = 1",
        "find the second derivative of sin(x) + cos(x) + tan(x) at x = 1",
        "average value of sin(x) + cos(x) + exp(x) from 0 to 2",
    ],
)
def test_rounded_symbolic_substitutions_finish_with_an_approximation(question: str) -> None:
    from app.core.config import Settings
    from app.modules.math.tools.block import _build_verified_block
    from app.modules.math.tools.extract import extract_math_intent

    intent = extract_math_intent(question)
    assert intent
    block = _build_verified_block(intent, Settings())
    assert block and block.canonical_answer
    reply = block.direct_reply or block.worked_reply
    assert reply and block.canonical_answer.startswith(r"\approx ")
    assert f"${block.canonical_answer}$" in reply
    assert r"= \approx" not in reply


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("average value of ln(x) on [0, 1]", "-1"),
        ("average value of x^2 from 0 to 3", "3"),
        ("a right triangle has hypotenuse 13 and one leg 5, find the other leg", "12"),
    ],
)
def test_workout_finishes_on_its_own_row(question: str, answer: str) -> None:
    from app.core.config import Settings
    from app.modules.math.tools.block import _build_verified_block
    from app.modules.math.tools.direct import maybe_direct_math_reply
    from app.modules.math.tools.extract import extract_math_intent

    intent = extract_math_intent(question)
    assert intent
    block = _build_verified_block(intent, Settings())
    assert block and block.canonical_answer == answer
    reply = maybe_direct_math_reply(block, question)
    assert reply and f"  \n$= {answer}$\n\n**Answer**" in reply


@pytest.mark.parametrize(
    ("question", "working", "answer"),
    [
        ("find the derivative of x^2/6 at x = 0.1", r"\frac{1}{10}", r"\frac{1}{30}"),
        ("find the second derivative of x^3/18 at x = 0.1", r"\frac{1}{10}", r"\frac{1}{30}"),
        ("(1234+i)(1234-i)", "1522756 - 1234i", "1522757"),
        (
            "(1234+i)/(1234-i)",
            r"\frac{1522755 + 2468i}{1522757}",
            r"\frac{1522755}{1522757} + \frac{2468}{1522757} i",
        ),
        ("if f(x) = 0.1*x/3, find f(1)", r"\frac{1}{30}", r"\frac{1}{30}"),
        ("find the derivative of 0.1*x/3 at x = 1", r"\frac{1}{30}", r"\frac{1}{30}"),
        (
            "(0.1+i)/(0.3+i)",
            r"\frac{103}{100}",
            r"\frac{103}{109} + \frac{20}{109} i",
        ),
        ("if f(x) = (-x)^(1/3) + 0.1*x, find f(-8)", r"\frac{6}{5}", r"\frac{6}{5}"),
        ("average value of x/3 from 0 to 0.2", r"\frac{1}{5}", r"\frac{1}{30}"),
        ("average value of 0.1*x/3 from 0 to 2", r"\frac{1}{30}", r"\frac{1}{30}"),
        ("dot product of (1.234,2.345) and (1.234,2.345)", "1.522756 + 5.499025", "7.021781"),
        (
            "dot product of (100000000.1,100000000.2) and (100000000.1,-100000000)",
            "$= 0.01$",
            "0.01",
        ),
        ("dot product of (1234.5,2) and (1000,1)", "$= 1234502$", "1234502"),
        ("if f(x) = x/3, find f(0.1)", r"\frac{1}{10}", r"\frac{1}{30}"),
        ("(2+3i)/(-1+i)", r"(-1)^{2} + 1^{2}", r"\frac{1}{2} - \frac{5}{2} i"),
        ("sum of the first 20 whole numbers", r"0 + 1 + \cdots + 19", "190"),
        ("sum of the first 20 natural numbers", r"1 + 2 + \cdots + 20", "210"),
        ("sum of the first 2 even numbers", "2 + 4 =", "6"),
        ("sum of the first 3 odd numbers", "1 + 3 + 5 =", "9"),
        ("sum of the first 1 whole numbers", "$0$", "0"),
    ],
)
def test_working_matches_operands(question: str, working: str, answer: str) -> None:
    from app.core.config import Settings
    from app.modules.math.tools.block import _build_verified_block
    from app.modules.math.tools.direct import maybe_direct_math_reply
    from app.modules.math.tools.extract import extract_math_intent

    intent = extract_math_intent(question)
    assert intent
    block = _build_verified_block(intent, Settings())
    assert block and block.canonical_answer == answer
    reply = maybe_direct_math_reply(block, question)
    assert reply and working in reply
