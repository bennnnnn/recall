"""A counting demonstration belongs to the checked fact the learner is discussing."""

import asyncio
import json
from types import SimpleNamespace
from typing import Any, Literal

import pytest

from app.core.config import Settings
from app.core.readings import LIVE_READ, begin_turn, keep_for_turn
from app.modules.chat.decision import turn_decision
from app.modules.chat.decision.decider_read import decision_fields
from app.modules.chat.decision.lesson_questions import lesson_questions
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.turn_prep.followups import arithmetic_lesson
from app.services.stem.answer_fence import mark_server_answer_fences
from app.services.subjects.registry import counting_lesson, counting_problem


def _exchange(question: str, result: str) -> list[tuple[str, str]]:
    return [("user", question), ("assistant", f"```answer\nverified: true\n{result}\n```")]


def _read(choice: str, field: str = "counting") -> TurnDecision:
    fields = decision_fields(
        {
            "subject": {"choice": "everyday"},
            "picture": {"choice": "image"},
            "follow": {"choice": "draw"},
            field: {"choice": choice},
            **{name: {"noul": 0.0} for name in ("live", "asked", "think", "hard")},
        },
        has_earlier=True,
    )
    assert fields
    return TurnDecision(**fields)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "operation", "result"),
    [
        ("1+5", "add", "6"),
        ("What is two plus three?", "add", "5"),
        ("Six minus two", "subtract", "4"),
        ("What is twelve divided by three?", "divide", "4"),
        ("three times four", "multiply", "12"),
        ("3-3", "subtract", "0"),
        ("3*4", "multiply", "12"),
        ("12 ÷ 3", "divide", "4"),
        ("12 divided by 3", "divide", "4"),
        ("12/3", "divide", "4"),
        ("6 divided by 2?", "divide", "3"),
    ],
)
async def test_keep_counting_across_saved_replies(
    question: str, operation: str, result: str
) -> None:
    settings = Settings(math_tools_enabled=True)
    chat = _exchange(question, result)
    for line in ("Let me tap to count it", "How", "I lost track", "Animate it"):
        begin_turn()
        rows = [SimpleNamespace(role=r, content=c) for r, c in chat]
        assert "counting" in (lesson_questions(rows, line) or {})
        read = _read("show")
        assert (read.subject, read.picture) == ("maths", "none")
        keep_for_turn(LIVE_READ, asyncio.create_task(asyncio.sleep(0, result=read)))
        rows.append(SimpleNamespace(role="user", content=line))
        lesson = await arithmetic_lesson(line, rows, settings)
        assert lesson
        _, verified, reply = lesson
        assert verified.canonical_answer == result
        assert f'"operation":"{operation}"' in reply
        # Every card is tapped through: it never plays itself, nor offers to.
        assert "manual" not in reply and "watch me" not in reply
        assert reply.rstrip().endswith("```")
        assert '"type":"arithmetic"' not in reply
        chat = [("user", line), ("assistant", mark_server_answer_fences(reply))]


@pytest.mark.parametrize(
    "line",
    [
        "show me carrying in columns",
        "I counted 7",
        "9+5",
        "just the answer",
        "show -2+3 moving",
        "animate 3.4+1",
        "animate 7/3",
        "show 3+4+5 moving",
        "animate 11+3",
        "animate (3+4) squared",
        "show 3+4% moving",
        "animate √3+4",
        "animate 3+4!",
        "animate 3+4²",
        "animate 3+4 squared",
        "show 3 plus 4 plus 3",
        "show 2 times 3 percent",
        "animate 12 divided by 3 with 15 objects",
        "show 12 divided by 3 with 12.5 apples",
        "animate 4 + 2, then 4 * 2",
        "show 4 + 2 with 4 apples and 3 pears",
        "show 4 + 2 with 4 apples and 2 pears and 4 oranges",
    ],
)
def test_do_not_substitute_a_previous_fact(line: str) -> None:
    assert counting_problem(_exchange("1+5", "6"), line) is None


@pytest.mark.parametrize(
    ("line", "fact"),
    [
        ("Let me tap to solve 12 divided by 3.", "12÷3"),
        ("Show 2 plus 3 using dots.", "2+3"),
        ("Show 3 times 4 with 3 groups of 4 objects.", "3*4"),
        ("Explain 6 minus 5 with 6 counters.", "6-5"),
        ("Teach 12 ÷ 3 by sharing 12 apples equally among three kids.", "12÷3"),
    ],
)
def test_one_counting_fact_can_restate_its_operands(line: str, fact: str) -> None:
    assert counting_problem([], line) == fact
    assert "counting" in (lesson_questions([], line) or {})


def test_check_the_adjacent_exchange_and_release_other_intents() -> None:
    assert counting_problem(_exchange("3+3", "7"), "how") is None
    assert counting_problem([("user", "3+3"), ("assistant", "6")], "how") is None
    assert (
        counting_problem([*_exchange("3+3", "6"), ("user", "hi"), ("assistant", "hi")], "how")
        is None
    )
    assert counting_problem(_exchange("1+5", "6"), "animate 4x3 for me") == "4*3"
    assert counting_problem([], "show 12 ÷ 4 using moving objects") == "12÷4"
    assert _read("other").picture == "image"


@pytest.mark.asyncio
@pytest.mark.parametrize("problem", ["0+0", "3-0", "0÷2"])
async def test_no_tap_invitation_when_there_are_no_moves(problem: str) -> None:
    lesson = await counting_lesson(
        problem, Settings(math_tools_enabled=True), mode="show", line="I am stuck"
    )
    assert lesson
    assert "Tap" not in lesson[1]


@pytest.mark.asyncio
@pytest.mark.parametrize("problem", ["2+3", "8-3", "2*3", "12÷3"])
@pytest.mark.parametrize(("mode", "line"), [("hint", "nudge me"), ("show", "just a hint please")])
async def test_a_hint_never_counts_to_the_result(
    problem: str, mode: Literal["show", "hint"], line: str
) -> None:
    lesson = await counting_lesson(problem, Settings(math_tools_enabled=True), mode=mode, line=line)
    assert lesson
    verified, reply = lesson
    assert verified.response_intent and not verified.response_intent.reveal_answer
    assert verified.canonical_answer and verified.canonical_answer not in reply
    assert "```" not in reply


@pytest.mark.parametrize("line", ["Show ten frames for 7 + 5.", "Show an array of 3 x 4."])
def test_explicit_teaching_request_keeps_its_representation(line: str) -> None:
    assert counting_problem([], line) is None
    assert counting_problem(_exchange("1+5", "6"), line) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("start", "line", "fact", "answer"),
    [
        (
            "12÷3",
            "Same 12 apples, but now share them among 4 kids. Let me tap to deal them again.",
            "12÷4",
            "3",
        ),
        ("12÷3", "Deal them to 4 children now.", "12÷4", "3"),
        ("3*4", "Show those 3 rows with 5 objects each instead.", "3*5", "15"),
        ("7-3", "Start with 9 counters and remove the same 3 counters.", "9-3", "6"),
        ("3+2", "This time show 3 objects joining 6 more.", "3+6", "9"),
    ],
)
async def test_recount_changes_the_inputs_and_verifies_the_new_board(
    start: str, line: str, fact: str, answer: str
) -> None:

    from app.modules.math.tools.direct_counting import verified_counting_fence

    settings = Settings(math_tools_enabled=True)
    first = await counting_lesson(start, settings, line="Show me", mode="show")
    assert first
    saved = mark_server_answer_fences(first[1])
    rows = [
        SimpleNamespace(role="user", content=start),
        SimpleNamespace(role="assistant", content=saved),
    ]
    assert "counting" in (lesson_questions(rows, line) or {})
    rows.append(SimpleNamespace(role="user", content=line))
    for choice in ("other", "show"):
        begin_turn()
        keep_for_turn(LIVE_READ, asyncio.create_task(asyncio.sleep(0, result=_read(choice))))
        result = await arithmetic_lesson(line, rows, settings)
        if choice == "other":
            assert result is None
            continue
        assert result
        problem, verified, reply = result
        assert problem == fact and verified.canonical_answer == answer
        body = reply.split("\n")[1]
        board = json.loads(body)
        assert board["answer"] == answer
        assert board["object"] == json.loads(first[1].split("\n")[1])["object"]
        assert verified_counting_fence(body, verified)
        assert not verified_counting_fence(first[1].split("\n")[1], verified)
        assert not verified_counting_fence(json.dumps({**board, "object": "?"}), verified)
        assert (
            counting_problem(
                [("user", line), ("assistant", mark_server_answer_fences(reply))], "Replay"
            )
            == fact
        )


@pytest.mark.asyncio
async def test_recount_declines_unbound_ambiguous_or_incomplete_data() -> None:
    first = await counting_lesson(
        "12÷3", Settings(math_tools_enabled=True), line="Show", mode="show"
    )
    assert first
    saved = mark_server_answer_fences(first[1])
    chat = [("user", "12÷3"), ("assistant", saved)]
    for line in (
        "Now use 6 counters",
        "Now 12 apples among 5 groups",
        "12 items and 0 groups",
        "12.5 apples in 4 groups",
        "12 apples in 4 groups then 2 more",
        "20 items among 5 people",
    ):
        assert counting_problem(chat, line) is None
    change = "12 apples among 4 kids"
    assert counting_problem(_exchange("12÷3", "4"), change) is None
    assert counting_problem([*chat, ("user", "hello"), ("assistant", "Hi!")], change) is None
    assert (
        counting_problem([("user", "12÷3"), ("assistant", saved.replace("🍎", "😄"))], change)
        is None
    )


@pytest.mark.asyncio
async def test_checked_column_work_can_be_reopened_as_a_board_to_tap() -> None:
    from app.modules.math.tools.work_specs import arithmetic_work_spec

    settings = Settings(math_tools_enabled=True)
    lesson = await counting_lesson("2+3", settings, mode="show", line="Show me")
    assert lesson
    work = arithmetic_work_spec(lesson[0])
    assert work
    chat = _exchange("What is two plus three?", "5")
    answer = chat[-1][1]
    line = "Let me tap to count it"
    for data, expected in [
        (work.model_dump(), "2+3"),
        (dict(work.model_dump(), operands=["1", "4"]), None),
    ]:
        reply = "```arithmetic\n" + json.dumps(data) + "\n```\n" + answer
        chat[-1] = ("assistant", reply)
        assert counting_problem(chat, line) == expected
        if expected:
            begin_turn()
            keep_for_turn(LIVE_READ, asyncio.create_task(asyncio.sleep(0, result=_read("show"))))
            result = await arithmetic_lesson(line, [*chat, ("user", line)], settings)
            assert result and '"type":"counting"' in result[2] and '"result":5' in result[2]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("line", "choice", "answer", "cells"),
    [
        ("Draw 1/3 versus 1/4", "compare", r"\frac{1}{3} > \frac{1}{4}", [(1, 3), (1, 4)]),
        ("Compare 2/6 and 1/3", "compare", r"\frac{2}{6} = \frac{1}{3}", [(2, 6), (1, 3)]),
        ("Show 3/4 of 2/3", "multiply", r"\frac{1}{2}", [(8, 12), (6, 12)]),
    ],
)
async def test_fraction_read_selects_only_the_task(
    line: str, choice: str, answer: str, cells: list[tuple[int, int]]
) -> None:
    begin_turn()
    assert "fraction_view" in (lesson_questions([], line) or {})
    assert _read("other", "fraction_view").picture == "image"
    read = _read(choice, "fraction_view")
    assert (read.subject, read.picture, read.follow) == ("maths", "none", "none")
    keep_for_turn(LIVE_READ, asyncio.create_task(asyncio.sleep(0, result=read)))
    lesson = await arithmetic_lesson(line, [], Settings(math_tools_enabled=True))
    assert lesson
    _, verified, reply = lesson
    assert verified.canonical_answer == answer
    assert '"type":"fraction_bar"' in reply
    for filled, slots in cells:
        assert f'"filled":{filled},"slots":{slots}' in reply


@pytest.mark.parametrize(
    "line",
    ["Show synthetic division of (x+1)^10000 by x-1", "show me the unit circle at 30 degrees"],
)
def test_a_line_without_a_small_fact_reads_no_lesson(
    line: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Asked on the event loop for every message: the lesson reader expanded the power there."""
    from app.modules.math.tools.extractors import teaching

    monkeypatch.setattr(teaching, "extract_teaching_intent", lambda text: pytest.fail(text))
    assert counting_problem([], line) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("english", [True, False])
async def test_only_a_line_the_card_can_answer_is_asked_about_it(
    english: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A card kept from a Spanish line must not take away the picture the line asks for."""
    asked: list[dict[str, Any] | None] = []

    async def read(*args: Any, lesson: dict[str, Any] | None, **kwargs: Any) -> None:
        asked.append(lesson)

    monkeypatch.setattr(turn_decision, "read_decision", read)
    settings = Settings(math_tools_enabled=True, live_read_enabled=True)
    task = turn_decision.start_turn_decision(
        settings, "Dibuja 2 + 3 con manzanas", recent=[], english_card=english
    )
    assert task
    await task
    assert ("counting" in (asked[0] or {})) is english
