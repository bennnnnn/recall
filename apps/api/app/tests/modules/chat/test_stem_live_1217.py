"""The live STEM round of 2026-12-17: a practice card held to the server's solve of its
question, and "explain step 3" held to a reply that has a step 3."""

from __future__ import annotations

from typing import Any

import pytest

from app.modules.chat.card_grading import answered_cards, verdict_line
from app.modules.chat.decision.posed_read import PosedPick
from app.modules.chat.follow_up_read import follow_up_from
from app.modules.chat.quiz_check import server_verdicts
from app.modules.chat.quiz_hold import judged
from app.modules.chat.quiz_values import Verdict
from app.modules.chemistry.extractors.reaction_ask import in_formulas

# chem #13: keyed C (O2 limiting, 50.4 g); its own numbers have Mg run out first (19.9 g, D).
_CARD: dict[str, Any] = {
    "label": "Exercise 1",
    "question": (
        "12.0 g of magnesium reacts with 20.0 g of oxygen gas: 2Mg + O2 -> 2MgO. Which is the "
        "limiting reactant and what mass of MgO forms? (M(Mg) = 24.305 g/mol, M(O2) = 32.00 "
        "g/mol, M(MgO) = 40.305 g/mol)"
    ),
    "options": [
        "Mg limiting, 39.8 g MgO",
        "O2 limiting, 25.2 g MgO",
        "O2 limiting, 50.4 g MgO",
        "Mg limiting, 19.9 g MgO",
    ],
    "answer": 2,
    "explanation": (
        "n(Mg) = 12.0 / 24.305 = 0.4937 mol, so 0.4937 / 2 = 0.2469 reaction units. n(O2) = "
        "20.0 / 32.00 = 0.6250 mol, so 0.6250 / 1 = 0.6250 reaction units. O2 has the fewer "
        "units, so it limits. n(MgO) = 0.6250 × 2 = 1.250 mol, and m = 1.250 × 40.305 = 50.4 g."
    ),
}


def _settings() -> Any:
    from app.core.config import get_settings

    return get_settings().model_copy(update={"quiz_check_wait_seconds": 30.0})


def test_an_equations_coefficient_is_no_amount() -> None:
    # "2Mg" is two magnesium atoms, never 2 mg; "24.305 g/mol" is a molar mass, no amount.
    question = in_formulas(_CARD["question"])
    assert question is not None
    ask = question.ask()
    assert ask is not None and ask.species == "MgO"


@pytest.mark.asyncio
async def test_the_live_card_is_held_to_the_server() -> None:
    [found] = await server_verdicts([_CARD], _settings(), confirm_keys=True)
    assert found == Verdict(3, ())
    # Its own working never reaches D: the wrong key goes, never shown.
    assert judged(_CARD, found) is None


@pytest.mark.asyncio
async def test_the_learners_right_answer_is_graded_right() -> None:
    from app.modules.chat.quiz_cards import PracticeCard

    card = PracticeCard(
        _CARD["label"],
        _CARD["question"],
        tuple(_CARD["options"]),
        _CARD["answer"],
        explanation=_CARD["explanation"],
    )
    [item] = await answered_cards([(card, "d")], _settings())
    assert item.server is not None and item.server.right == 3
    line = verdict_line(item)
    assert line is not None
    assert "D (Mg limiting, 19.9 g MgO), is right" in line
    assert "The card's answer, C (O2 limiting, 50.4 g MgO), is wrong." in line


# math #31-#33: a log solve whose one numbered step is 1, a statistics reply and a
# completing-the-square reply, neither of which numbers a step.
_CHAT = [
    ("user", "solve 5^x = 20, answer to 3 sf"),
    (
        "assistant",
        "**Solution**\n\n**1. Take $\\log_{5}$ of both sides**\n$x = \\log_{5} 20$\n\n"
        "```answer\nx \\approx 1.86\n```",
    ),
    ("user", "find the mean, median and standard deviation of 4, 8, 6, 5, 3, 7, 9"),
    (
        "assistant",
        "**Solution**\n\n**Mean formula**\n$\\bar{x} = \\frac{\\sum x}{n}$\n\n"
        "$\\sum x = 42$\n$\\bar{x} = 6$\n\n**Standard deviation formula**\n$\\sigma = 2$",
    ),
    ("user", "write x^2 + 6x + 2 in vertex form by completing the square"),
    (
        "assistant",
        "**Given**\n$a = 1$\n$b = 6$\n$c = 2$\n\n**Solution**\n\n"
        "**Completing the square formula**\n"
        "$x^2 + bx + c = \\left(x + \\frac{b}{2}\\right)^2 + c - \\frac{b^2}{4}$\n\n"
        "**Substitution**\n$y = \\left(x + \\frac{6}{2}\\right)^2 + 2 - \\frac{6^2}{4}$\n"
        "$y = (x + 3)^2 + 2 - 9$\n$y = (x + 3)^2 - 7$\n\n"
        "```answer\ny = (x + 3)^2 - 7\n```",
    ),
]


def test_a_step_no_named_reply_has_is_the_last_replys_line_of_working() -> None:
    # The read named the statistics reply (message 4); it has no step 3.
    follow = follow_up_from(PosedPick(kind="explain", message=4, part="step 3"), _CHAT)
    assert follow is not None
    assert follow.asked == "write x^2 + 6x + 2 in vertex form by completing the square"
    assert (follow.part, follow.part_text) == ("step 3", "$y = (x + 3)^2 + 2 - 9$")


def test_a_step_the_named_reply_numbers_stays_there() -> None:
    numbered = [*_CHAT, ("user", "thanks"), ("assistant", "1. a\n2. b\n3. c")]
    follow = follow_up_from(PosedPick(kind="explain", message=2, part="step 1"), numbered)
    assert follow is not None and follow.asked == "solve 5^x = 20, answer to 3 sf"
    # The last reply numbers step 3: it is that reply's, by its words.
    last = follow_up_from(PosedPick(kind="explain", message=4, part="step 3"), numbered)
    assert last is not None and last.text == "1. a\n2. b\n3. c" and last.part_text is None


# Review of #3117: a step stays with the reply that has it.
_KE = "**Solution**\n$KE = \\frac{1}{2}mv^2$\n$KE = \\frac{1}{2}(2)(3)^2$\n$KE = 9$ J"


def test_a_reply_with_no_working_in_between_takes_no_step() -> None:
    chat = [
        ("user", "KE of a 2 kg ball at 3 m/s?"),
        ("assistant", _KE),
        ("user", "what does J stand for?"),
        ("assistant", "J is the joule, the unit of energy."),
    ]
    follow = follow_up_from(PosedPick(kind="explain", message=2, part="step 3"), chat)
    assert follow is not None and follow.text == _KE
    assert follow.part_text == "$KE = 9$ J"


def test_a_step_in_a_named_part_is_that_parts_line() -> None:
    reply = "(a)\n$u = 0$\n$a = 2$\n\n(b)\n$v = u + at$\n$v = 0 + 2(5) = 10$"
    chat = [("user", "(a) the start (b) the speed after 5 s"), ("assistant", reply)]
    # The label after the step, too (review of #3117, round 2: part (a)'s line was quoted).
    for named in ("part b step 2", "step 2 of part b", "step 2 in (b)", "step 2 for part (b)"):
        follow = follow_up_from(PosedPick(kind="explain", message=2, part=named), chat)
        assert follow is not None and follow.part_text == "$v = 0 + 2(5) = 10$"
    for part in ("part b step 3", "part a step 3"):
        none = follow_up_from(PosedPick(kind="explain", message=2, part=part), chat)
        assert none is not None and none.part_text is None
    # Parts no reader finds: no line quoted, never part (a)'s counted as part b's.
    bold = [chat[0], ("assistant", reply.replace("(a)", "**(a)**").replace("(b)", "**(b)**"))]
    follow = follow_up_from(PosedPick(kind="explain", message=2, part="part b step 2"), bold)
    assert follow is not None and follow.part_text is None


def test_the_users_own_step_stays_theirs() -> None:
    chat = [
        ("user", "check my work:\n2x + 3 = 7\n2x = 10\nx = 5"),
        ("assistant", "**Solution**\n$2x + 3 = 7$\n$2x = 4$\n$x = 2$"),
    ]
    follow = follow_up_from(PosedPick(kind="explain", message=1, part="step 2"), chat)
    assert follow is not None and follow.role == "user"


@pytest.mark.parametrize(
    ("reply", "line"),
    [
        ("```python\nsolution = x\ny = 2\n```\n**Solution**\n$a = 1$\n$b = 2$", "$b = 2$"),
        ("Title\n=====\n$a = 1$\n$b = 2$", "$b = 2$"),
    ],
)
def test_code_and_a_heading_rule_are_no_working(reply: str, line: str) -> None:
    from app.modules.chat.step_reference import working_line

    assert working_line(reply, 2) == line


def test_a_bracketed_step_number_is_a_step() -> None:
    from app.modules.chat.step_reference import numbers_step

    assert numbers_step("(1) Move the 3 over.\n(2) Divide by 2.", 2)


def test_a_closing_look_hides_no_part_of_the_problem() -> None:
    from app.modules.physics.extract import extract_physics_intent

    kicked = (
        "A ball is kicked at 20 m/s at 30°. Use 10 m/s² for g. Find (a) the max height "
        "(b) the range."
    )
    base = extract_physics_intent(kicked)
    asked = extract_physics_intent(kicked + " draw it")
    assert base is not None and asked is not None
    assert asked.physics_op == base.physics_op
    spring = (
        "A spring of k = 200 N/m is compressed by a 2 kg block moving at 3 m/s. maximum "
        "compression? animate it. animate it"
    )
    twice = extract_physics_intent(spring)
    assert twice is not None and twice.physics_op == "spring_compression_from_speed"
