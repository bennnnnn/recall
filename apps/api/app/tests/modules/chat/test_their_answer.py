"""A verdict on the student's own answer, from the STEM round's real turns (2026-12-06).

- "I got X" beside a question, or the student's own working line, got the working and its
  card and no word on theirs (lena#48, #68, #73; ravi#22, #55, #95): a note asks for that
  line beside every calculation laid out, and maths' server-written reply no longer
  answers a message that states a result of theirs.
- A card answered with the answer alone got a slip invented for it (ravi#14, #26, #86): the
  grading note says the message holds no working.
- A lesson card's wrong answer got "Correct!" (lena#102, #137): the lesson's contract no
  longer tells the reply to judge "whatever the card was keyed to".
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.chat import card_grading
from app.modules.chat.card_grading import ANSWER_ALONE, AnsweredCard, answer_alone, grading_note
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.prompt_constants.conversation import CHECK_BEFORE_VERDICT
from app.modules.chat.prompt_constants.lesson_flow import lesson_judge_contract
from app.modules.chat.prompt_constants.practice import THEIR_SLIPS_ONLY
from app.modules.chat.prompt_constants.worked import (
    POINTS_BACK_NOTE,
    RESULT_CHECK_CONTRACT,
    THEIR_ANSWER_NOTE,
)
from app.modules.chat.quiz_cards import PracticeCard
from app.modules.chat.turn_trace import begin_turn_trace
from app.modules.chat.worked.worked_lead import drop_recap_tail
from app.modules.chat.worked.worked_render import WorkedLayout
from app.modules.math import tools as mt
from app.modules.math.tools.direct import maybe_direct_math_reply
from app.services.solving import VerifiedSolveBlock
from app.services.stem.student_claim import has_stated_result
from app.tests.fakes import isolated_settings
from app.tests.modules.chat.test_decided_turn import _card_read, _turn
from app.tests.modules.chat.test_grading_verdicts import _no_word

_SETTINGS = isolated_settings()

# The students' own words.
_LENA_48 = (
    "An arithmetic sequence has first term 3 and common difference 4. Find the 20th term and "
    "the sum of the first 20 terms. I got 83 for the 20th term"
)
_LENA_68 = "Find the area under y = 3x² from x = 1 to x = 3. I got 27, is that right?"
_RAVI_22 = "triangle base 10 cm height 6 cm. area = 10 x 6 = 60 cm^2 right?"
_RAVI_55 = "force 20 N at 0.5 m from pivot, moment = 20/0.5 = 40 Nm"


def _read(subject: str, follow: str = "none", **fields: Any) -> TurnDecision:
    return TurnDecision.model_validate(
        {"live": False, "subject": subject, "think": False, "follow": follow, **fields}
    )


@pytest.mark.parametrize(
    ("content", "subject", "fields"),
    [
        (_LENA_48, "maths", {"worked": WorkedLayout()}),
        (_RAVI_22, "maths", {"worked": WorkedLayout()}),
        (_RAVI_55, "physics", {"worked": WorkedLayout()}),
        (_LENA_68, "maths", {"verified_subject": VerifiedSolveBlock(text="26", subject="math")}),
    ],
    ids=["lena-48", "ravi-22", "ravi-55", "lena-68"],
)
@pytest.mark.asyncio
async def test_a_calculation_laid_out_asks_for_the_verdict_on_theirs(
    content: str, subject: str, fields: dict[str, Any]
) -> None:
    trace = begin_turn_trace("new")
    ctx = _turn(content, _read(subject), **fields)
    await decide_from_the_read(ctx, _SETTINGS)
    assert "their_answer" in trace.prompt_rules
    notes = [str(message["content"]) for message in ctx.prompt_messages[:-1]]
    assert THEIR_ANSWER_NOTE in notes
    assert ctx.prompt_messages[-1]["content"] == content


@pytest.mark.parametrize(
    ("read", "fields"),
    [
        (_read("maths", work=False), {}),
        (_read("maths"), {"worked": WorkedLayout(), "instant_reply": "26"}),
        (_read("maths", follow="draw"), {"worked": WorkedLayout()}),
        (_read("maths", follow="practice"), {"worked": WorkedLayout()}),
    ],
    ids=["nothing-laid-out", "server-reply", "show-it", "practice"],
)
@pytest.mark.asyncio
async def test_no_verdict_note_where_nothing_is_worked_out(
    read: TurnDecision, fields: dict[str, Any]
) -> None:
    trace = begin_turn_trace("new")
    ctx = _turn(_RAVI_22, read, **fields)
    await decide_from_the_read(ctx, _SETTINGS)
    assert "their_answer" not in trace.prompt_rules


def _said(content: str) -> SimpleNamespace:
    return SimpleNamespace(role="user", content=content, completion=None)


@pytest.mark.parametrize(
    ("subject", "fields", "expected"),
    [
        ("chemistry", {}, True),
        (
            "chemistry",
            {"recent_messages": [_said("how many grams of NaCl from 10 g of it")]},
            False,
        ),
        ("maths", {}, False),
        ("chemistry", {"verified_subject": VerifiedSolveBlock(text="11 g", subject="math")}, False),
    ],
    ids=["points-back", "first-message", "maths", "solved"],
)
@pytest.mark.asyncio
async def test_a_mass_of_it_is_the_substance_the_chat_was_on(
    subject: str, fields: dict[str, Any], expected: bool
) -> None:
    """ "how many grams of NaCl from 10 g of it", after sodium, was worked as 10 g of NaCl."""
    begin_turn_trace("new")
    said = [_said("molar mass of sodium"), _said("how many grams of NaCl from 10 g of it")]
    fields = {"worked": WorkedLayout(), "recent_messages": said, **fields}
    ctx = _turn("how many grams of NaCl from 10 g of it", _read(subject), **fields)
    await decide_from_the_read(ctx, _SETTINGS)
    notes = [message["content"] for message in ctx.prompt_messages]
    assert (POINTS_BACK_NOTE in notes) is expected


def test_the_note_grades_their_lines_as_written_and_only_what_they_gave() -> None:
    # ravi#73 worked the chat's earlier 0.5 kg into "3 x 4200 x (80 - 20) = 756000 J";
    # kofi#42 graded a force the student never gave.
    assert "its Given and working those values, never an earlier problem's" in THEIR_ANSWER_NOTE
    assert "never a part they gave no answer to" in THEIR_ANSWER_NOTE
    assert THEIR_SLIPS_ONLY in THEIR_ANSWER_NOTE
    assert "no `Yours`" in RESULT_CHECK_CONTRACT


def test_their_converted_form_is_checked_before_the_verdict() -> None:
    # ravi#119: "19/12 = 1 5/12" graded "Correct" on its 19/12.
    assert "open on the check itself" in CHECK_BEFORE_VERDICT
    assert "a mixed number or a decimal, is a value of its own" in CHECK_BEFORE_VERDICT
    assert "say plainly was wrong" in CHECK_BEFORE_VERDICT


def test_maths_server_reply_leaves_a_stated_result_to_the_model() -> None:
    # lena#68: the server's working for the area, 26, and no word on their 27.
    settings = Settings(math_tools_enabled=True)
    question = "Find the area under y = 3x² from x = 1 to x = 3."
    for text, direct in ((question, True), (_LENA_68, False)):
        intent = mt.extract_math_intent(text)
        assert intent is not None
        block = mt._build_verified_block(intent, settings)
        assert block is not None
        assert bool(maybe_direct_math_reply(block, text)) is direct
    # A work check's own reply grades their working, and still answers.
    checked = "I got x = 4 for 3x - 2 = 10, is that right?"
    intent = mt.extract_math_intent(checked)
    assert intent is not None
    block = mt._build_verified_block(intent, settings)
    assert block is not None and block.grades_work
    assert has_stated_result(checked)
    assert maybe_direct_math_reply(block, checked)


# ravi#14, #26, #86, #59, kofi#50: the cards and the students' messages.
_NOTEBOOKS = PracticeCard(
    "Exercise 1",
    "A school buys 5 identical notebooks and a $6 pen set, spending $41 in total. How much "
    "does one notebook cost?",
    ("$9.40", "$8.20", "$6", "$7"),
    3,
)
_PLANK = PracticeCard(
    "Exercise 1",
    "A loading plank 8 m long lifts a crate 2 m onto a truck bed. What is its ideal "
    "mechanical advantage, and what ideal effort pushes a 640 N crate up it?",
    (
        "IMA = 16, effort = 40 N",
        "IMA = 2, effort = 320 N",
        "IMA = 4, effort = 160 N",
        "IMA = 4, effort = 320 N",
    ),
    2,
)
_PLANET = PracticeCard(
    "Exercise 1",
    "A planet has three times the Earth's mass and twice the Earth's radius. What would a "
    "70 kg person weigh on its surface?",
    ("514.5 N", "686 N", "1029 N", "2058 N"),
    0,
)


@pytest.mark.parametrize(
    ("message", "card", "pick", "alone"),
    [
        ("8.20", _NOTEBOOKS, "b", True),
        ("B", _NOTEBOOKS, "b", True),
        ("IMA 4 effort 320 N", _PLANK, "d", True),
        ("g = 9.8 x 3/2 = 14.7, W = 1029 N so C", _PLANET, "c", False),
        ("5.18", _PLANET, "other", True),
        ("for the exercise i get 5.18 m/s², 9.81 x 0.5279", _PLANET, "other", False),
        ("I think it's B", _NOTEBOOKS, "b", True),
        ("8.2", _NOTEBOOKS, "b", True),
        ("(x-3)(x+2) so B", _NOTEBOOKS, "b", False),
        ("B because the pen set is shared between the notebooks", _NOTEBOOKS, "b", False),
    ],
)
def test_an_answer_alone_is_told_apart_from_working(
    message: str, card: PracticeCard, pick: str, alone: bool
) -> None:
    item = AnsweredCard(card, pick)
    assert answer_alone(message, [item]) is alone
    note = str(grading_note([item], message))
    assert (ANSWER_ALONE in note) is alone


def test_a_lessons_unchecked_card_is_graded_by_its_note() -> None:
    # lena#102: B (18.00) for a card keyed C (9.00) got "Correct!", the contract having said
    # to judge it "whatever the card was keyed to".
    contract = lesson_judge_contract(2, unchecked=True)
    assert "graded as the note on its card says" in contract
    assert 'If the note grades it right, open with "Correct!"' in contract
    assert 'If it grades it wrong: Open with "Not quite"' in contract


# lena#48 as a model answered it: the laid-out working, its cards, then the verdict on their 83,
# which the recap pass took as the working said again (every number in it is the working's or
# the question's) and dropped.
_LAID_OUT_48 = """**Given**
$a_1 = 3$
$d = 4$
$n = 20$

**Solution**

**Nth term of an arithmetic sequence formula**
$a_n = a_1 + (n-1)d$

**Substitution**
$a_{20} = 3 + (20-1) \\times 4$
$a_{20} = 3 + 76$
$a_{20} = 79$

**Answer (a)**

```answer
verified: false
a_{20} = 79
```

**Substitution**
$S_{20} = \\frac{20}{2}(3 + 79)$
$S_{20} = 820$

**Answer (b)**

```answer
verified: false
S_{20} = 820
```
"""


def test_the_verdict_on_their_number_is_no_recap() -> None:
    verdict = (
        "Your 83 is close but not quite: the 20th term is 19 steps of 4 after the first, so "
        "$3 + 19 \\times 4 = 79$. The sum of the first 20 terms is 820, as above."
    )
    kept = drop_recap_tail(f"{_LAID_OUT_48}\n{verdict}\n", _LENA_48)
    assert verdict in kept
    # The working said again, with no number of theirs, still goes.
    recap = "So $a_{20} = 3 + 76$\n$a_{20} = 79$"
    summary = "The sum is 820."
    again = drop_recap_tail(f"{_LAID_OUT_48}\n{recap}\n\n{summary}\n", _LENA_48)
    assert recap not in again
    assert summary in again


def test_ravi_22s_verdict_stays_though_the_working_halves_their_60() -> None:
    # Their 60 is a number their own line reaches ("10 x 6 = 60"), and the working writes it
    # too (1/2 x 60): the verdict naming it is still theirs (review of #2903).
    laid_out = (
        "**Given**\n$b = 10$\n$h = 6$\n\n**Substitution**\n$A = \\frac{1}{2} \\times 60$\n"
        "$A = 30$\n\n**Answer**\n\n```answer\nverified: false\nA = 30\n```\n"
    )
    verdict = (
        "Not quite. Your 10 × 6 = 60 is the rectangle's area. A triangle is half of that. So "
        "the area is 30 cm², not 60."
    )
    assert verdict in drop_recap_tail(f"{laid_out}\n{verdict}\n", _RAVI_22)


@pytest.mark.asyncio
async def test_the_turn_tells_the_note_an_answer_came_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # ravi#14: "8.20" alone, graded through the turn's read.
    monkeypatch.setattr(card_grading, "server_verdicts", _no_word)
    card = (
        '```quiz\n{"label": "Exercise 1", "question": "A school buys 5 identical notebooks and '
        'a $6 pen set, spending $41 in total. How much does one notebook cost?", "options": '
        '["$9.40", "$8.20", "$6", "$7"], "answer": 3}\n```'
    )
    recent = [SimpleNamespace(role="assistant", content=f"Try this one.\n\n{card}")]
    ctx = _turn("8.20", _card_read(["b"]), recent_messages=recent)
    await decide_from_the_read(ctx, _SETTINGS)
    assert any(ANSWER_ALONE in str(message["content"]) for message in ctx.prompt_messages)


def test_a_right_claim_keeps_no_recap_and_a_subscript_is_no_claim() -> None:
    # "I got 79": right, the card's own value, so the working said again still goes; "I got
    # a_20 = 83": their number is 83, never the 20 the question also writes (review of #2903).
    recap = "So $a_{20} = 3 + 76$\n$a_{20} = 79$"
    summary = "The sum is 820."
    right = _LENA_48.replace("I got 83 for the 20th term", "I got 79 for the 20th term")
    again = drop_recap_tail(f"{_LAID_OUT_48}\n{recap}\n\n{summary}\n", right)
    assert recap not in again
    subscripted = _LENA_48.replace("I got 83 for the 20th term", "I got a_20 = 83, is that right?")
    verdict = "Your 83 is one step too far: $3 + 76$ gives 79, not 83.\n\nThe sum is 820."
    assert verdict in drop_recap_tail(f"{_LAID_OUT_48}\n{verdict}\n", subscripted)
