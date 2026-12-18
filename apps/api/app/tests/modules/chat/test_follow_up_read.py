"""One read for what a short follow-up line is about, for the reply and the questions under it
(``chat.follow_up_read``).

A 53-turn Grade 8 physics chat (2026-11-18): "explain step 2" after a water-pressure answer
explained Newton's second law from seven turns back, "and b?" answered half of part b, and
the questions under three replies were about the problem before. The posed read that names
the message failed validation on 7 of 12 calls: it answered "changes": null.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core import readings
from app.core.config import Settings
from app.models.orm import User
from app.modules.chat.decision import posed_read
from app.modules.chat.decision.posed_read import PosedPick, read_posed, start_posed_read
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.follow_up_read import (
    FollowUp,
    follow_up_for_turn,
    follow_up_from,
    followed_for_questions,
    note_the_follow_up,
)
from app.modules.chat.follow_up_thread import Followed, thread_problem
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.turn_trace import begin_turn_trace
from app.tests.fakes import isolated_settings

pytestmark = pytest.mark.usefixtures("thread_sympy_executor")

_LAMP = (
    "A 75Ω lamp and 150Ω heater are connected in parallel across a 150V potential difference.\n"
    "a) What is the equivalent resistance of the two items?\n"
    "b) Find the currents flowing through the two items.\n"
    "c) What current flows through the entire circuit?\n"
    "just do a first"
)
_WATER = (
    "A rectangular container of base 50 cm by 30 cm is filled with water to a depth of 5 cm. "
    "How much is the pressure exerted at the base?"
)
_WATER_REPLY = "**Given** h = 0.05 m\n\n**Substitution** P = 1000 × 10 × 0.05\n\nP = 500 Pa"
_CHAT = [
    ("user", "State and explain the three Newton's laws of motion."),
    ("assistant", "1. First law ... 2. Second law: F = ma ... 3. Third law ..."),
    ("user", _WATER),
    ("assistant", _WATER_REPLY),
]


def _rows(pairs: list[tuple[str, str]]) -> list[SimpleNamespace]:
    return [SimpleNamespace(role=role, content=content) for role, content in pairs]


def test_a_null_list_of_changes_is_none() -> None:
    """The prompt's "otherwise" case: read as a failure, it voided the whole read."""
    pick = PosedPick.model_validate(
        {"kind": "other", "message": None, "problem": None, "changes": None}
    )
    assert pick.changes == []


def test_a_copy_past_its_cap_is_none_and_the_read_stands() -> None:
    pick = PosedPick.model_validate(
        {"kind": "explain", "message": 4, "part": "step 2", "problem": "x" * 700}
    )
    assert (pick.problem, pick.part, pick.message) == (None, "step 2", 4)


@pytest.mark.parametrize(
    ("pick", "expected"),
    [
        # "explain step 2": the answer just above, which numbers no step: its second line of
        # working is the step (``step_reference``).
        (
            PosedPick(kind="explain", message=4, part="step 2"),
            FollowUp(
                "explain",
                "assistant",
                _WATER_REPLY,
                _WATER,
                None,
                "step 2",
                "**Substitution** P = 1000 × 10 × 0.05",
            ),
        ),
        # A part the message labels: its own words are quoted.
        (
            PosedPick(kind="solve", message=1, part="(b)"),
            FollowUp(
                "solve",
                "user",
                _LAMP,
                None,
                None,
                "b",
                "Find the currents flowing through the two items.",
            ),
        ),
        # A label no message has names nothing; the message still stands.
        (
            PosedPick(kind="solve", message=1, part="e"),
            FollowUp("solve", "user", _LAMP, None, None, None, None),
        ),
    ],
)
def test_the_read_is_held_to_the_chat(pick: PosedPick, expected: FollowUp) -> None:
    chat = _CHAT if pick.kind == "explain" else [("user", _LAMP), ("assistant", "R = 50 Ω")]
    assert follow_up_from(pick, chat) == expected


@pytest.mark.parametrize(
    "pick",
    [
        None,
        PosedPick(kind="other", message=4),
        PosedPick(kind="answer", message=4),
        PosedPick(kind="explain", message=None),
        PosedPick(kind="explain", message=9),
    ],
)
def test_no_message_named_is_no_follow_up(pick: PosedPick | None) -> None:
    assert follow_up_from(pick, _CHAT) is None


def test_a_reply_the_line_follows_is_the_problem_it_answered() -> None:
    follow = follow_up_from(PosedPick(kind="explain", message=4), _CHAT)
    assert follow is not None and follow.problem == _WATER


@pytest.mark.asyncio
async def test_the_read_begun_as_the_turn_loads_is_the_solves_too() -> None:
    """One call: the solve after the prep takes the read begun beside it."""
    readings.begin_turn()
    pairs = [("user", _LAMP), ("assistant", "**Answer** R = 50 Ω")]
    pick = PosedPick(kind="solve", message=1, part="b")
    model = AsyncMock(return_value=pick)
    with patch.object(posed_read, "pick_posed", model):
        start_posed_read(Settings(), "and b?", _rows(pairs))
        posed = await read_posed(Settings(), "and b?", _rows(pairs))
        follow = await follow_up_for_turn("and b?", seconds=1.0)
    assert model.await_count == 1
    # Part b alone, never every part again: the statement and b's own words.
    assert posed is not None and posed.problem == (
        "A 75Ω lamp and 150Ω heater are connected in parallel across a 150V potential "
        "difference. Find the currents flowing through the two items."
    )
    assert follow is not None and follow.part_text == (
        "Find the currents flowing through the two items."
    )


def _turn(content: str, read: TurnDecision | None) -> StreamContext:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[
            {"role": "system", "content": "rules"},
            {"role": "user", "content": _WATER},
            {"role": "assistant", "content": _WATER_REPLY},
            {"role": "user", "content": content},
        ],
        run_title=False,
        user_message_content=content,
        reserved_tokens=100,
        max_output_tokens=100,
    )
    ctx.user = User(id=uuid4(), email="a@b.c", plan="pro")
    future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
    future.set_result(read)
    ctx.live_read = future  # type: ignore[assignment]
    return ctx


@pytest.mark.asyncio
async def test_the_reply_is_told_which_message_and_step_the_line_follows() -> None:
    readings.begin_turn()
    trace = begin_turn_trace("new")
    model = AsyncMock(return_value=PosedPick(kind="explain", message=4, part="step 2"))
    with patch.object(posed_read, "pick_posed", model):
        start_posed_read(isolated_settings(), "explain step 2", _rows(_CHAT))
        ctx = _turn("explain step 2", None)
        loop = asyncio.get_running_loop()
        await note_the_follow_up(ctx, isolated_settings(), loop.time() + 1.0)
    note = ctx.prompt_messages[-2]
    assert note["role"] == "system"
    assert note["content"].startswith('Answer this message about your reply to "A rectangular')
    # The reply numbers no step 2: its second line of working is the step (``step_reference``).
    assert 'its part step 2: "**Substitution** P = 1000 × 10 × 0.05"' in note["content"]
    assert ctx.prompt_messages[-1] == {"role": "user", "content": "explain step 2"}
    assert "follow_up.explain" in trace.prompt_rules


@pytest.mark.asyncio
async def test_no_read_says_nothing() -> None:
    readings.begin_turn()
    ctx = _turn("explain step 2", None)
    before = list(ctx.prompt_messages)
    await note_the_follow_up(ctx, isolated_settings(), asyncio.get_running_loop().time() + 0.1)
    assert ctx.prompt_messages == before


def _read(follow: str) -> TurnDecision:
    return TurnDecision.model_validate(
        {"live": False, "subject": "physics", "think": False, "follow": follow}
    )


@pytest.mark.asyncio
async def test_the_questions_follow_the_named_problem_or_none_for_a_line_alone() -> None:
    readings.begin_turn()
    # The turn's read says the line stands alone: the questions follow no earlier problem.
    assert followed_for_questions(_turn("Explain scientific notation.", _read("none"))) == (
        Followed(None)
    )
    # Neither read answered: the questions are chosen as before.
    assert followed_for_questions(_turn("why?", _read("explain"))) is None
    # The follow-up read named a message: its problem.
    model = AsyncMock(return_value=PosedPick(kind="explain", message=4))
    with patch.object(posed_read, "pick_posed", model):
        start_posed_read(isolated_settings(), "why?", _rows(_CHAT))
        await follow_up_for_turn("why?", seconds=1.0)
    assert followed_for_questions(_turn("why?", _read("explain"))) == Followed(_WATER)


@pytest.mark.asyncio
async def test_an_instant_reply_s_questions_follow_the_read_it_never_noted() -> None:
    """Review: an instant reply asks for no follow-up note, so the read begun as the turn
    loaded was never kept, and the questions under it fell back to the word rules."""
    readings.begin_turn()
    model = AsyncMock(return_value=PosedPick(kind="explain", message=4))
    with patch.object(posed_read, "pick_posed", model):
        start_posed_read(isolated_settings(), "why?", _rows(_CHAT))
        await asyncio.sleep(0)
    assert followed_for_questions(_turn("why?", _read("explain"))) == Followed(_WATER)


_COINS = (
    "When 10 similar coins are dropped into a graduated cylinder the level of the water rose "
    "from 75 mL to 100 mL. What is the average volume of each coin?"
)


def test_a_line_the_read_says_stands_alone_follows_no_earlier_problem() -> None:
    """ "Explain the advantage of using scientific notation." after the coins kept the coins'
    questions (t03): the word rules walked back to the last line naming a subject."""
    prior = _rows([("user", _COINS), ("assistant", "Each coin is 2.5 mL.")])
    line = "Explain the advantage of using scientific notation."
    assert thread_problem(line, prior) == _COINS
    assert thread_problem(line, prior, followed=Followed(None)) is None
    assert thread_problem("why?", prior, followed=Followed(_COINS)) == _COINS
    # A followed message that is no subject problem gives none.
    assert thread_problem("why?", prior, followed=Followed("thanks a lot")) is None


@pytest.mark.asyncio
async def test_a_begun_read_leaves_the_turns_readings_to_the_pool() -> None:
    """The turn's readings go to the SymPy pool; the begun call stays on the loop. Kept as a
    task, it failed to pickle and every reading of the turn was declined (live, 2026-11-18)."""
    import pickle

    readings.begin_turn()
    with patch.object(posed_read, "pick_posed", AsyncMock(return_value=None)):
        start_posed_read(Settings(), "and b?", _rows([("user", _LAMP), ("assistant", "50 Ω")]))
        copied = pickle.loads(pickle.dumps(readings._MEMO.get()))  # noqa: S301 - our own
        assert posed_read.posed_started("and b?") is not None
    assert [value.task for value in copied.values()] == [None]


@pytest.mark.wall_clock
@pytest.mark.asyncio
async def test_small_talk_waits_for_no_read() -> None:
    """A light turn takes the read only when it is already in; it never holds the reply."""
    readings.begin_turn()
    slow = asyncio.Event()

    async def late(*_args: Any) -> PosedPick:
        await slow.wait()
        return PosedPick(kind="explain", message=4)

    with patch.object(posed_read, "pick_posed", late):
        start_posed_read(isolated_settings(), "ok thanks", _rows(_CHAT))
        ctx = _turn("ok thanks", None)
        ctx.lightweight_turn = True
        loop = asyncio.get_running_loop()
        started = loop.time()
        await note_the_follow_up(ctx, isolated_settings(), started + 5.0)
        assert loop.time() - started < 0.5
        slow.set()
        posed_read.stop_posed_read()
    assert ctx.prompt_messages[-2]["content"] == _WATER_REPLY


@pytest.mark.asyncio
async def test_a_lesson_step_reads_the_reply_its_own_way() -> None:
    readings.begin_turn()
    lesson = "## Lesson 1: Pressure\n\nPressure is force per area.\n\nReady for Lesson 2?"
    model = AsyncMock(return_value=PosedPick(kind="explain", message=2))
    rows = _rows([("user", "teach me pressure"), ("assistant", lesson)])
    with patch.object(posed_read, "pick_posed", model):
        start_posed_read(isolated_settings(), "why?", rows)
        ctx = _turn("why?", None)
        ctx.recent_messages = rows
        before = list(ctx.prompt_messages)
        await note_the_follow_up(ctx, isolated_settings(), asyncio.get_running_loop().time() + 1)
    assert ctx.prompt_messages == before


def test_a_reply_whose_question_was_not_shown_is_no_problem() -> None:
    follow = follow_up_from(PosedPick(kind="explain", message=1), [("assistant", _WATER_REPLY)])
    assert follow is not None and follow.problem is None


_TICKETS = (
    "ok whatever. A school play sold 40 tickets for $380. Adult tickets are $12 and child "
    "tickets are $7. How many of each were sold?"
)
_TICKETS_REPLY = "**Answer** a = 20, c = 20"


def _ticket_turn(content: str, follow: str) -> StreamContext:
    read = TurnDecision.model_validate(
        {"live": False, "think": False, "subject": "maths", "follow": follow}
    )
    ctx = _turn(content, read)
    ctx.prompt_messages[1:3] = [
        {"role": "user", "content": _TICKETS},
        {"role": "assistant", "content": _TICKETS_REPLY},
    ]
    return ctx


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("line", "follow", "noted"),
    [
        # stem-math-a#24 (2026-12-03): the read said the line stands alone; the posed read's
        # "solve" of the tickets was noted anyway, and the reply worked the tickets again.
        ("Graph y = 2x - 1 and y = -x + 5 and find where they meet", "none", False),
        # A line that follows the problem keeps its note, numbers and all (review of #2799).
        ("solve it to 2 decimal places", "solve", True),
        ("round to 1 dp", "change", True),
        ("using 2 equations", "solve", True),
        ("in 3 steps", "solve", True),
        ("with g = 9.8", "change", True),
    ],
)
async def test_a_solve_pick_is_noted_unless_the_line_stands_alone(
    line: str, follow: str, noted: bool
) -> None:
    readings.begin_turn()
    pairs = [("user", _TICKETS), ("assistant", _TICKETS_REPLY)]
    with patch.object(
        posed_read, "pick_posed", AsyncMock(return_value=PosedPick(kind="solve", message=1))
    ):
        start_posed_read(isolated_settings(), line, _rows(pairs))
        ctx = _ticket_turn(line, follow)
        before = list(ctx.prompt_messages)
        await note_the_follow_up(ctx, isolated_settings(), asyncio.get_running_loop().time() + 1.0)
    assert (ctx.prompt_messages != before) is noted
    # The questions under the reply follow what the note follows.
    followed = followed_for_questions(ctx)
    assert followed is not None
    assert (followed.problem == _TICKETS) is noted


def test_a_photo_since_the_problem_ends_its_thread() -> None:
    """A worksheet photo sent after the ladder holds the problems the chat is on: "and for 2
    my teacher got 10 cm" got the ladder's chips (QA chat, 2026-12-09)."""
    ladder = (
        "a 5 m ladder leans on a wall with its foot 1.4 m from the wall. how high up the wall "
        "does it reach"
    )
    photo = "new worksheet ugh\n[Image: /attachments/00000000-0000-0000-0000-000000000001/file]"
    prior = _rows(
        [("user", ladder), ("assistant", "h = 4.8 m"), ("user", photo), ("assistant", "x = 6")]
    )
    line = "and for 2 my teacher got 10 cm, is that right?"
    assert thread_problem(line, prior, followed=Followed(ladder)) is None
    assert thread_problem("why?", prior) is None
    # A photo whose own caption states the problem is that problem.
    captioned = f"{ladder}\n[Image: /attachments/00000000-0000-0000-0000-000000000001/file]"
    with_caption = _rows([("user", captioned), ("assistant", "h = 4.8 m")])
    assert thread_problem("why?", with_caption, followed=Followed(captioned)) == captioned
    # Without the photo the ladder is still the thread.
    before = _rows([("user", ladder), ("assistant", "h = 4.8 m")])
    assert thread_problem("why?", before, followed=Followed(ladder)) == ladder


def test_a_photo_put_back_in_the_prompt_ends_the_thread_too() -> None:
    """The live shape (review of #2990): the worksheet just sent comes back in the prompt as
    a list of parts, which the walk read as no message at all."""
    ladder = (
        "a 5 m ladder leans on a wall with its foot 1.4 m from the wall. how high up the wall "
        "does it reach"
    )
    photo = {
        "role": "user",
        "content": [
            {"type": "text", "text": "new worksheet ugh"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ],
    }
    prior = [
        {"role": "user", "content": ladder},
        {"role": "assistant", "content": "h = 4.8 m"},
        photo,
        {"role": "assistant", "content": "x = 6"},
    ]
    line = "and for 2 my teacher got 10 cm, is that right?"
    assert thread_problem(line, prior, followed=Followed(ladder)) is None
    assert thread_problem("why?", prior) is None


def test_a_problem_the_assistant_posed_keeps_its_thread_after_an_older_photo() -> None:
    """A chat opened with a scan, then a practice card's problem: "why divide by 5?" follows
    the posed problem, which no user line holds (review of #2990)."""
    posed = "A car accelerates from rest to 20 m/s in 5 s. What is its acceleration?"
    scan = "Solve this\n[Image: /attachments/00000000-0000-0000-0000-000000000001/file]"
    prior = _rows(
        [
            ("user", scan),
            ("assistant", "x = 6"),
            ("user", "give me one to practise"),
            ("assistant", f"Try this one:\n\n**{posed}**"),
        ]
    )
    assert thread_problem("why divide by 5?", prior, followed=Followed(posed)) == posed


_LADDER = (
    "a 5 m ladder leans on a wall with its foot 1.4 m from the wall. how high up the wall "
    "does it reach"
)


def test_a_captioned_problem_photo_in_the_prompt_keeps_its_thread() -> None:
    """The captioned photo comes back as a list of parts: its text part is the problem, and
    the thread holds (review of #2990)."""
    photo = {
        "role": "user",
        "content": [
            {"type": "text", "text": _LADDER},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ],
    }
    prior = [photo, {"role": "assistant", "content": "h = 4.8 m"}]
    assert thread_problem("why?", prior) == _LADDER
    assert thread_problem("why?", prior, followed=Followed(_LADDER)) == _LADDER


def test_a_posed_problem_with_bold_inside_keeps_its_thread() -> None:
    """The read keeps a posed problem plain; the reply wrote part of it in bold (review of
    #2990)."""
    posed = "A car accelerates from rest to 20 m/s in 5 s. What is its acceleration?"
    scan = "Solve this\n[Image: /attachments/00000000-0000-0000-0000-000000000001/file]"
    reply = (
        "Try this:\n\n**A car accelerates from rest to 20 m/s in 5 s.** What is its acceleration?"
    )
    prior = _rows([("user", scan), ("assistant", "x = 6"), ("assistant", reply)])
    assert thread_problem("why divide by 5?", prior, followed=Followed(posed)) == posed


def test_a_pasted_text_is_the_users_words_not_a_photo() -> None:
    """A pasted text file or a document is read as the user's own words: only a photo ends
    the thread (review of #2990)."""
    pasted = "here's my working\n[File (text/plain; pasted)]\nh^2 = 25 - 1.96"
    prior = _rows(
        [("user", _LADDER), ("assistant", "h = 4.8 m"), ("user", pasted), ("assistant", "ok")]
    )
    assert thread_problem("why use cosine?", prior, followed=Followed(_LADDER)) == _LADDER


@pytest.mark.asyncio
async def test_a_line_about_no_subject_follows_no_problem() -> None:
    """ "another one" after a joke: the turn's read calls it everyday, so the questions follow
    no earlier problem, never the ramp's (QA chat, 2026-12-10)."""
    readings.begin_turn()
    everyday = TurnDecision.model_validate(
        {"live": False, "subject": "everyday", "think": False, "follow": "more"}
    )
    assert followed_for_questions(_turn("another one", everyday)) == Followed(None)
    # A read that names no subject is no answer: the questions are chosen as before.
    unnamed = TurnDecision.model_validate({"live": False, "think": False, "follow": "more"})
    assert followed_for_questions(_turn("why?", unnamed)) is None
    # A line about the problem's own subject follows the problem the follow-up read names.
    model = AsyncMock(return_value=PosedPick(kind="explain", message=4))
    with patch.object(posed_read, "pick_posed", model):
        start_posed_read(isolated_settings(), "why?", _rows(_CHAT))
        await follow_up_for_turn("why?", seconds=1.0)
    assert followed_for_questions(_turn("why?", _read("more"))) == Followed(_WATER)


@pytest.mark.asyncio
async def test_the_note_is_said_whatever_the_subject() -> None:
    """The reply's note beside "explain step 2" is every subject's: a read that calls the
    line everyday still notes it (review of #2993)."""
    readings.begin_turn()
    model = AsyncMock(return_value=PosedPick(kind="explain", message=4, part="step 2"))
    everyday = TurnDecision.model_validate(
        {"live": False, "subject": "everyday", "think": False, "follow": "explain"}
    )
    with patch.object(posed_read, "pick_posed", model):
        start_posed_read(isolated_settings(), "explain step 2", _rows(_CHAT))
        ctx = _turn("explain step 2", everyday)
        loop = asyncio.get_running_loop()
        await note_the_follow_up(ctx, isolated_settings(), loop.time() + 1.0)
    assert ctx.prompt_messages[-2]["content"].startswith("Answer this message about your reply")


@pytest.mark.asyncio
async def test_a_money_line_keeps_its_thread() -> None:
    """A tapped "What if the rate was 7%?" after a loan question is read as money: its
    questions are chosen as before, never none (review of #2993)."""
    readings.begin_turn()
    money = TurnDecision.model_validate(
        {"live": False, "subject": "money", "think": False, "follow": "change"}
    )
    assert followed_for_questions(_turn("What if the rate was 7%?", money)) is None
