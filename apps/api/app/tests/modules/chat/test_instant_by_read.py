"""An instant reply the read says the message did not ask for gives way to the model (QA,
2026-11-22)."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.chat.decision.instant_by_read import instant_reply_by_read
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.prompt.prompt_repeats import REPLY_POLICIES
from app.modules.chat.prompt_constants.format import READER_NOTE
from app.modules.web_search import LOCATION_ASK_OPENING
from app.services.solving import SubjectName, VerifiedSolveBlock

_SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]
_ASK = f"{LOCATION_ASK_OPENING}, so I can't answer that for where you are."


def _read(**fields: Any) -> asyncio.Task[TurnDecision | None]:
    decision = TurnDecision.model_validate(
        {"live": False, "subject": "everyday", "think": False, **fields}
    )

    async def answer() -> TurnDecision | None:
        return decision

    return asyncio.ensure_future(answer())


def _ctx(
    reply: str | None,
    read: asyncio.Future[TurnDecision | None] | None,
    verified: object = None,
    **fields: Any,
) -> Any:
    turn = {
        "followup_problem": None,
        "prior_count": 0,
        "prompt_messages": [],
        "recent_messages": [],
        "user_message_content": "",
        "solve_set_aside": False,
        "figure": None,
        "chart": None,
        "formal": None,
        "money": None,
        "server_worked": verified is not None,
        **fields,
    }
    return SimpleNamespace(instant_reply=reply, live_read=read, verified_subject=verified, **turn)


@pytest.mark.asyncio
async def test_a_location_ask_goes_when_the_read_needs_no_live_facts() -> None:
    """ "you think it means I am sad?" after a dream got the canned location ask."""
    ctx = _ctx(_ASK, _read(follow="answer"))
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply is None


@pytest.mark.asyncio
async def test_a_location_ask_stays_for_a_nearby_search() -> None:
    ctx = _ctx(_ASK, _read(live=True, query="pharmacy near me"))
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply == _ASK


@pytest.mark.parametrize(
    ("line", "query"),
    [
        # maya#45 (the app's own chip) and daniel#142, 500-turn chat test, 2026-12-03.
        ("Best nursing schools in ohio?", "best nursing schools in Ohio"),
        (
            "where can i get a cheap oil change near east point, like saturday morning",
            "cheap oil change East Point GA Saturday morning",
        ),
    ],
)
@pytest.mark.asyncio
async def test_a_location_ask_goes_when_the_read_says_the_place_is_named(
    line: str, query: str
) -> None:
    ctx = _ctx(_ASK, _read(live=True, query=query, place=True), user_message_content=line)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply is None


@pytest.mark.parametrize("place", [False, None], ids=["near-me", "no-answer"])
@pytest.mark.asyncio
async def test_a_location_ask_stays_when_no_place_is_named(place: bool | None) -> None:
    ctx = _ctx(_ASK, _read(live=True, query="coffee shops near me", place=place))
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply == _ASK


@pytest.mark.parametrize("follow", ["explain", "more"])
@pytest.mark.asyncio
async def test_a_verified_instant_reply_goes_when_it_is_asked_explained(follow: str) -> None:
    ctx = _ctx(
        "**Given** ... ```answer\nC = 62.80 cm\n```", _read(follow=follow), verified=object()
    )
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply is None


@pytest.mark.asyncio
async def test_without_a_read_the_instant_reply_stands() -> None:
    ctx = _ctx(_ASK, None)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply == _ASK
    solved = _ctx("**Given** ...", _read(follow="none"), verified=object())
    await instant_reply_by_read(solved, _SETTINGS)
    assert solved.instant_reply == "**Given** ..."


# The block a physics solve of "wouldnt V_th just be 10 V?" told the reply (500-turn chat
# test, 2026-12-03, aisha#32), and the turn's prompt and chat around it.
_LINE = "wouldnt V_th just be 10 V? the 3 ohm is removed"
_LAST = "Take a 10 V source, 2 \u03a9 in series and a 3 \u03a9 load: V_Th = 10 V, R_Th = 2 \u03a9."
_POLICY = REPLY_POLICIES[0]
_BLOCK = VerifiedSolveBlock(text="Verified physics result: I = V / R = 3.33 A", subject="physics")
_PROMPT = [
    {"role": "system", "content": "Rules."},
    {"role": "system", "content": f"{_BLOCK.text}\nShow the verified working.\n\n{_POLICY}"},
    {"role": "user", "content": _LINE},
]
_CHAT = [
    SimpleNamespace(role="assistant", content=_LAST),
    SimpleNamespace(role="user", content=_LINE),
]


def _turn(read: asyncio.Future[TurnDecision | None], **fields: Any) -> Any:
    turn = {
        "prior_count": 6,
        "prompt_messages": list(_PROMPT),
        "recent_messages": _CHAT,
        "user_message_content": _LINE,
        **fields,
    }
    return _ctx(None, read, _BLOCK, **turn)


@pytest.mark.parametrize("follow", ["explain", "more"])
@pytest.mark.asyncio
async def test_a_solve_of_a_line_about_the_last_reply_goes(follow: str) -> None:
    """A line about the last reply, its numbers the reply's, is no new problem: its solve goes,
    card, pictures, the result and the notes about it. Its subject's policy stays, the
    scan-layout note the solve took away comes back, and the tool loop does not solve the line
    again (review of #2746)."""
    ctx = _turn(_read(follow=follow))
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.verified_subject is None and ctx.solve_set_aside is True
    contents = [m["content"] for m in ctx.prompt_messages]
    assert contents == ["Rules.", _POLICY, READER_NOTE, _LINE]


@pytest.mark.asyncio
async def test_a_new_problem_the_read_takes_for_a_follow_up_keeps_its_check() -> None:
    """Review of #2746: "how do I solve 3x + 4 = 19 step by step?" may read as explain; its
    numbers are its own, not the last reply's."""
    line = "how do I solve 3x + 4 = 19 step by step?"
    ctx = _turn(_read(follow="explain"), user_message_content=line)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.verified_subject is _BLOCK


_SOLVED = "$2x + 5 = 17$  \n$2x = 12$  \n$x = 6$."


@pytest.mark.parametrize(
    ("chat", "line", "goes"),
    [
        # A variant of the last problem is a new one (review of #2746).
        ([_SOLVED], "explain how to solve 2x + 5 = 21 step by step", False),
        # A number at a sentence's end is still the reply's: "so R_Th = 2.4.".
        (["Short the source: so R_Th = 2.4."], "why is R_Th 2.4?", True),
        # A regenerate: the reply being redone solved this same line; the one before it is
        # the last reply the line could be about.
        (
            ["Plants make sugar from light.", "LINE", "$3x + 4 = 19$, so $x = 5$."],
            "how do I solve 3x + 4 = 19 step by step?",
            False,
        ),
    ],
)
@pytest.mark.asyncio
async def test_only_a_line_made_of_the_last_reply_s_numbers_loses_its_solve(
    chat: list[str], line: str, goes: bool
) -> None:
    rows = [
        SimpleNamespace(role="user" if text == "LINE" else "assistant", content=text)
        for text in chat
    ]
    rows = [
        SimpleNamespace(role=row.role, content=line if row.role == "user" else row.content)
        for row in rows
    ]
    if not any(row.role == "user" for row in rows):
        rows.append(SimpleNamespace(role="user", content=line))
    ctx = _turn(_read(follow="explain"), user_message_content=line, recent_messages=rows)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert (ctx.verified_subject is None) is goes


@pytest.mark.asyncio
async def test_a_lesson_s_line_gets_no_scan_layout_note_back() -> None:
    """A lesson lays out its own sections: the note was never there to give back."""
    lesson = [
        SimpleNamespace(
            role="assistant", content=f"### Lesson 1: Thevenin\n\n{_LAST}\n\nWhich is it, a or b?"
        ),
        SimpleNamespace(role="user", content=_LINE),
    ]
    ctx = _turn(_read(follow="explain"), recent_messages=lesson)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.verified_subject is None
    assert READER_NOTE not in [m["content"] for m in ctx.prompt_messages]


def test_a_solve_set_aside_is_not_offered_to_the_tool_loop() -> None:
    from app.modules.chat.transport.stream_paths import _LoopGate

    turn = SimpleNamespace(
        user_message_content="wait, why does 2x + 5 = 17 give x = 6?",
        lightweight_turn=False,
        instant_reply=None,
        verified_subject=None,
        search_sources=[],
        solve_timed_out=False,
        photo_missed=False,
        picture_declined=False,
        solve_set_aside=True,
    )
    assert "sympy" in _LoopGate.of(turn).skip_tools  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("follow", "fields"),
    [
        # A new problem, a change to the last one: the solve answers the line.
        ("none", {}),
        ("change", {}),
        # "why?" after a projectile, "5 kg" after "what is its mass?": the subjects solved
        # the problem it points back to.
        ("explain", {"followup_problem": "A ball is thrown up at 20 m/s."}),
        ("answer", {"followup_problem": "A 5 kg block slides down a 30° slope."}),
        # An answer of its own numbers to a reply that set no question: "What equation would
        # you like to solve?", then "2x + 5 = 21".
        (
            "answer",
            {
                "user_message_content": "2x + 5 = 21",
                "recent_messages": [
                    SimpleNamespace(role="assistant", content="What would you like to solve?"),
                    SimpleNamespace(role="user", content="2x + 5 = 21"),
                ],
            },
        ),
        # A pick of a problem the reply listed is that problem, its numbers the reply's
        # (review of #2896).
        (
            "pick",
            {
                "user_message_content": "the second one, 5x - 2 = 13",
                "recent_messages": [
                    SimpleNamespace(
                        role="assistant",
                        content="I can work $2x + 3 = 9$ or $5x - 2 = 13$. Which one?",
                    ),
                    SimpleNamespace(role="user", content="the second one, 5x - 2 = 13"),
                ],
            },
        ),
        # A question about no maths of its own asks for no answer (review of #2896).
        (
            "answer",
            {
                "user_message_content": "is x = 5 right for 2x + 5 = 15?",
                "recent_messages": [
                    SimpleNamespace(role="assistant", content="So $x = 4$. Does that make sense?"),
                    SimpleNamespace(role="user", content="is x = 5 right for 2x + 5 = 15?"),
                ],
            },
        ),
        # A reply that ends on maths it only states asks nothing (review of #2896).
        (
            "answer",
            {
                "user_message_content": "I got x = 7 for 3x - 4 = 17, right?",
                "recent_messages": [
                    SimpleNamespace(role="assistant", content="So the answer is $x = 4$."),
                    SimpleNamespace(role="user", content="I got x = 7 for 3x - 4 = 17, right?"),
                ],
            },
        ),
    ],
)
@pytest.mark.asyncio
async def test_a_solve_the_line_asks_for_stays(follow: str, fields: dict[str, Any]) -> None:
    ctx = _turn(_read(follow=follow), **fields)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.verified_subject is _BLOCK
    assert ctx.prompt_messages == _PROMPT


@pytest.mark.asyncio
async def test_without_a_read_in_time_the_solve_stands() -> None:
    late: asyncio.Future[TurnDecision | None] = asyncio.get_running_loop().create_future()
    settings = Settings(_env_file=None, live_read_wait_seconds=0.01)  # type: ignore[call-arg]
    ctx = _turn(late)
    await instant_reply_by_read(ctx, settings)
    assert ctx.verified_subject is _BLOCK


# lena#11 (STEM round, 2026-12-06): a practice card on 3x + 7 ≥ 19, answered "x ≥ 12".
_CARD = (
    "Here's one to try, building on the inequality we just solved.\n\n```quiz\n"
    '{"label": "Exercise 1", "question": "Solve the inequality $3x + 7 \\\\ge 19$.", '
    '"options": ["$x \\\\ge 4$", "$x \\\\ge \\\\frac{26}{3}$", "$x \\\\ge 12$", '
    '"$x \\\\le 4$"], "answer": 0, "explanation": "Subtract 7, then divide by 3.", '
    '"plain": true}\n```\n'
)
_POSED = "Now try one yourself: solve $5x - 3 = 2x + 9$. What do you get?"


@pytest.mark.parametrize(
    ("last", "line", "follow"),
    [
        # Answers whose numbers are none of the reply's: the card or the question decides.
        (_CARD, "x ≥ 5", "answer"),
        (_CARD, "x ≥ 4", "pick"),
        (_POSED, "x = 4", "answer"),
    ],
)
@pytest.mark.asyncio
async def test_the_student_s_answer_is_never_solved_as_a_problem(
    last: str, line: str, follow: str
) -> None:
    """The line answers the reply's card or question: its own solve goes, card, picture and
    all, so the card is graded and the posed question keyed (``decided_turn``)."""
    chat = [
        SimpleNamespace(role="assistant", content=last),
        SimpleNamespace(role="user", content=line),
    ]
    ctx = _turn(_read(follow=follow), user_message_content=line, recent_messages=chat)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.verified_subject is None and ctx.solve_set_aside is True
    assert _BLOCK.text not in " ".join(m["content"] for m in ctx.prompt_messages)


@pytest.mark.asyncio
async def test_a_verified_instant_reply_to_the_answer_goes_too() -> None:
    chat = [
        SimpleNamespace(role="assistant", content=_CARD),
        SimpleNamespace(role="user", content="x ≥ 12"),
    ]
    ctx = _turn(_read(follow="answer"), user_message_content="x ≥ 12", recent_messages=chat)
    ctx.instant_reply = "**Answer**\n\n```answer\nx \\ge 12\n```"
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply is None and ctx.verified_subject is None


@pytest.mark.asyncio
@pytest.mark.parametrize("instant", [True, False])
@pytest.mark.parametrize("subject", ["math", "physics", "chemistry"])
async def test_a_hint_never_gets_the_solvers_working_or_card(
    subject: SubjectName, instant: bool
) -> None:
    block = VerifiedSolveBlock(text="Private checked solution", subject=subject)
    ctx = _ctx(
        "Full working" if instant else None,
        _read(hint_only=True),
        block,
        prompt_messages=[
            dict(role="system", content=block.text),
            dict(role="user", content="Guide me."),
        ],
        user_message_content="Guide me.",
    )
    await asyncio.sleep(0)  # the read is in: a solve with no instant reply never waits for it
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply is None
    assert ctx.verified_subject is None
    assert ctx.solve_set_aside
    assert block.text not in str(ctx.prompt_messages)


@pytest.mark.asyncio
async def test_work_already_graded_as_a_hint_keeps_its_verified_feedback() -> None:
    from app.services.solving import VerifiedMathBlock

    hint = "Which operation would undo multiplication?"
    block = VerifiedMathBlock(text="checked the written step", grades_work=True, direct_reply=hint)
    ctx = _ctx(hint, _read(hint_only=True), block)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply == hint and ctx.verified_subject is block


@pytest.mark.asyncio
async def test_a_hint_the_server_wrote_for_the_problem_stays() -> None:
    """ "Just a hint: 2x + 3 = 11" has the server's next move, its result already withheld."""
    from app.modules.math.response_intent import MathResponseIntent, MathResponseMode
    from app.services.solving import VerifiedMathBlock

    hint = "**Hint:** Subtract 3 from both sides. Try only that move, then send me your next line."
    block = VerifiedMathBlock(
        text="Hint-only request: the verified final result is withheld.",
        direct_reply=hint,
        response_intent=MathResponseIntent(mode=MathResponseMode.HINT, reveal_answer=False),
    )
    ctx = _ctx(hint, _read(hint_only=True), block)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply == hint and ctx.verified_subject is block


@pytest.mark.wall_clock
@pytest.mark.parametrize("money", [True, False])
@pytest.mark.asyncio
async def test_a_solved_turn_never_waits_to_learn_if_it_asked_for_a_hint(money: bool) -> None:
    """A solve or a calculation with no instant reply starts at once: the read still running
    is looked at later (``decided_turn``), never waited for here."""
    worked = SimpleNamespace(block="worked") if money else None
    ctx = _ctx(None, None, None if money else _BLOCK, money=worked, server_worked=True)
    ctx.live_read = asyncio.create_task(asyncio.sleep(30))
    started = time.monotonic()
    try:
        await instant_reply_by_read(ctx, _SETTINGS)
    finally:
        ctx.live_read.cancel()
    assert time.monotonic() - started < 0.2
    assert ctx.verified_subject is (None if money else _BLOCK)
