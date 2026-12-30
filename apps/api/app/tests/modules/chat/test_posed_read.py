"""The problem "do it" means, the assistant's too: a fast model's read (``chat.decision.posed_read``)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.chat.decision import posed_read
from app.modules.chat.decision.posed_read import Posed, PosedChange, PosedPick, read_posed

# The read asks the subject of the exchange before it in the SymPy pool.
pytestmark = pytest.mark.usefixtures("thread_sympy_executor")

_CAR = "A car travels 120 meters in 20 seconds. What is its speed?"
_POSED_CHAT = [
    ("user", "Give me physics question for grade 7th"),
    (
        "assistant",
        "Sure! A car travels **120 meters in 20 seconds**. What is its speed? \U0001f697",
    ),
]


def _rows(pairs: list[tuple[str, str]]) -> list[SimpleNamespace]:
    return [SimpleNamespace(role=role, content=content) for role, content in pairs]


async def _read(
    line: str, pick: PosedPick | None, pairs: list[tuple[str, str]] = _POSED_CHAT
) -> tuple[Posed | None, AsyncMock]:
    model = AsyncMock(return_value=pick)
    with patch.object(posed_read, "pick_posed", model):
        return await read_posed(Settings(), line, _rows(pairs)), model


@pytest.mark.asyncio
async def test_do_it_is_the_problem_the_assistant_posed() -> None:
    posed, model = await _read("Do it", PosedPick(kind="solve", message=2, problem=_CAR))
    assert posed == Posed(problem=_CAR, reply=_POSED_CHAT[1][1])
    assert model.await_args is not None
    conversation = model.await_args.args[2]
    # The assistant's messages are numbered too: the problem may be theirs.
    assert "[2] Assistant: Sure! A car travels **120 meters" in conversation


@pytest.mark.asyncio
async def test_a_problem_a_reply_does_not_hold_word_for_word_is_none() -> None:
    """The model's copy is checked against the reply; a reply is never taken whole."""
    made_up = PosedPick(kind="solve", message=2, problem="A car travels 150 m in 20 s.")
    assert (await _read("Do it", made_up))[0] is None
    # A user's message is the problem as typed, whatever the copy says.
    typed = [("user", _CAR), ("assistant", "6 m/s")]
    posed, _model = await _read("Step by step", PosedPick(kind="solve", message=1), typed)
    assert posed is not None and posed.problem == _CAR


@pytest.mark.parametrize(
    "pick",
    [
        None,
        PosedPick(kind="answer"),
        PosedPick(kind="other"),
        PosedPick(kind="solve", message=None),
        PosedPick(kind="solve", message=7, problem=_CAR),
    ],
)
@pytest.mark.asyncio
async def test_no_read_an_answer_or_an_offer_is_no_solve(pick: PosedPick | None) -> None:
    assert (await _read("do it", pick))[0] is None


_HISTORY_CHAT = [
    ("user", "When did World War II end?"),
    ("assistant", "It ended in 1945. Anything else?"),
]


@pytest.mark.parametrize(
    ("line", "pairs"),
    [
        ("Do it", [("user", _CAR)]),
        ("Can you also tell me how fast that is in kilometres per hour and why", _POSED_CHAT),
        # The review of aef64c847: after a reply with a number and a question but no
        # problem, every short line waited on the read.
        *(
            (line, _HISTORY_CHAT)
            for line in (
                "Who was the US president then?",
                "Tell me a joke",
                "Translate hello to French",
                "What's the weather in Paris?",
                "write a haiku about rain",
            )
        ),
        ("do it", [("user", "help me study"), ("assistant", "Want me to make a study plan?")]),
    ],
)
@pytest.mark.asyncio
async def test_a_line_after_an_exchange_with_no_problem_is_not_read(
    line: str, pairs: list[tuple[str, str]]
) -> None:
    posed, model = await _read(line, PosedPick(kind="solve", message=1), pairs)
    assert posed is None
    model.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_line_after_a_solved_problem_is_read() -> None:
    """The exchange's problem may be the user's, the reply its answer (a tapped what-if)."""
    typed = [("user", _CAR), ("assistant", "**Given** d = 120 m, t = 20 s ... v = 6 m/s")]
    pick = PosedPick(
        kind="change", message=1, problem=_CAR, changes=[_change("20 seconds", "10 s")]
    )
    posed, model = await _read("What if it took 10 s?", pick, typed)
    model.assert_awaited_once()
    assert posed == Posed(
        problem=_CAR, reply=typed[1][1], changed=True, changes=(("20 seconds", "10 s"),)
    )


def _change(given: str, new: str) -> PosedChange:
    return PosedChange(given=given, new=new)


@pytest.mark.asyncio
async def test_a_new_value_the_line_does_not_give_is_none() -> None:
    pick = PosedPick(
        kind="change", message=2, problem=_CAR, changes=[_change("20 seconds", "12 s")]
    )
    posed, _model = await _read("What if it took 10 s?", pick)
    assert posed is not None and posed.changes == (("20 seconds", None),)


_COULOMB = (
    "8. Two point charges, one of 3.0 C and the other of 2.0 C, are placed 5.0 m apart. "
    "Calculate the force which acts between them. (Take 1/(4\u03c0\u03b5\u2080) to be "
    "9.0 \u00d7 10\u2079 N m\u00b2/C\u00b2.)"
)
# The owner's chat (2026-11-16): a textbook's next question, physics with no problem of its
# own, changes both charges of the one before.
_REPEAT = (
    "9. The answer to question 8 is an enormous force \u2013 a coulomb is a huge unit for "
    "static charge, and we do not normally encounter point charges of anything like that "
    "size. Repeat the calculation but this time take the charges as 3.0 pC (p = pico- = "
    "\u00d7 10\u207b\u00b9\u00b2) and 2.0 \u03bcC."
)


@pytest.mark.asyncio
async def test_a_claimed_line_that_restates_values_is_read_with_every_change() -> None:
    """A long line a subject claims may change several values; the micro sign and the Greek
    mu are one prefix when the read's copy is checked against the line."""
    typed = [("user", _COULOMB), ("assistant", "**Answer** 2.16 \u00d7 10\u2079 N")]
    pick = PosedPick(
        kind="change",
        message=1,
        problem=_COULOMB,
        changes=[_change("3.0 C", "3.0 pC"), _change("2.0 C", "2.0 \u00b5C")],
    )
    model = AsyncMock(return_value=pick)
    with patch.object(posed_read, "pick_posed", model):
        posed = await read_posed(Settings(), _REPEAT, _rows(typed), claimed="physics")
        # Not claimed, the line is far too long to only refer to a problem.
        assert await read_posed(Settings(), _REPEAT, _rows(typed)) is None
    model.assert_awaited_once()
    assert posed is not None
    assert posed.changes == (("3.0 C", "3.0 pC"), ("2.0 C", "2.0 \u00b5C"))


@pytest.mark.asyncio
async def test_a_claimed_line_that_states_no_value_is_not_read() -> None:
    typed = [("user", _COULOMB), ("assistant", "**Answer** 2.16 \u00d7 10\u2079 N")]
    model = AsyncMock(return_value=PosedPick(kind="solve", message=1, problem=_COULOMB))
    with patch.object(posed_read, "pick_posed", model):
        for line in (
            "Explain why Coulomb's law gives such an enormous force here",
            # A number, but no value of a kind the problem gives: a force is what it asks.
            "Why is 2.16e9 N so large?",
            # Its own problem, values and all.
            "Two charges of 4.0 nC and 6.0 nC are 2.0 m apart. Find the force between them.",
        ):
            assert await read_posed(Settings(), line, _rows(typed), claimed="physics") is None
    model.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_read_is_kept_for_the_turn() -> None:
    from app.core import readings

    readings.begin_turn()
    model = AsyncMock(return_value=PosedPick(kind="solve", message=2, problem=_CAR))
    rows: list[Any] = _rows(_POSED_CHAT)
    with patch.object(posed_read, "pick_posed", model):
        first = await posed_read.posed_for_turn(Settings(), "Do it", rows)
        again = await posed_read.posed_for_turn(Settings(), "Do it", rows)
    assert first == again and first is not None
    model.assert_awaited_once()


@pytest.mark.asyncio
async def test_the_replys_cheer_after_the_problem_is_left_out() -> None:
    """A copy that runs on into "Give it a try!" is the problem without it, as typed."""
    chat = [
        ("user", "Give me a maths practice problem"),
        ("assistant", "Solve for x: 3x + 5 = 20. Give it a try! You've got this!"),
    ]
    pick = PosedPick(kind="solve", message=2, problem=chat[1][1])
    posed, _model = await _read("what's the answer", pick, chat)
    assert posed is not None and posed.problem == "Solve for x: 3x + 5 = 20."


@pytest.mark.asyncio
async def test_a_look_at_the_reply_that_gives_up_leaves_the_turns_readings() -> None:
    """The re-review of 35970e984: the look ran in the turn's own readings, so a pool that
    gave up on it declined them all and the turn's own solve read nothing."""
    from app.core import readings

    readings.begin_turn()
    model = AsyncMock(return_value=PosedPick(kind="solve", message=2, problem=_CAR))
    with (
        patch("app.core.sympy_executor.run_sympy", AsyncMock(side_effect=TimeoutError)),
        patch.object(posed_read, "pick_posed", model),
    ):
        assert await read_posed(Settings(), "Do it", _rows(_POSED_CHAT)) is None
    model.assert_not_awaited()
    assert not readings.readings_declined()
    assert await readings.read_off_loop(len, "abc", timeout=5) == 3


@pytest.mark.asyncio
async def test_stop_cancels_the_read() -> None:
    """The read runs inside the turn: Stop cancelling the turn cancels the model call."""
    asked = asyncio.Event()
    cancelled = asyncio.Event()

    async def slow(*_args: Any) -> PosedPick:
        asked.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise
        raise AssertionError("never answered")

    with patch.object(posed_read, "pick_posed", slow):
        turn = asyncio.create_task(read_posed(Settings(), "Do it", _rows(_POSED_CHAT)))
        await asyncio.wait_for(asked.wait(), timeout=5)
        turn.cancel()
        with pytest.raises(asyncio.CancelledError):
            await turn
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_a_regenerate_reads_the_chat_without_the_reply_it_redoes() -> None:
    """The review of aef64c847: regenerating "Do it" showed the read the answer being
    replaced as the latest reply, so the problem's reply was the old answer."""
    from typing import cast
    from uuid import uuid4

    from app.modules.chat.turn_prep.augment import reads_window
    from app.modules.chat.turn_prep.request import TurnRequest

    rows = [
        SimpleNamespace(id=uuid4(), role=role, content=content)
        for role, content in (*_POSED_CHAT, ("user", "Do it"), ("assistant", "6 m/s."))
    ]
    request = cast(
        "TurnRequest",
        SimpleNamespace(recent_messages=rows, omit_message_ids={rows[-1].id}, content="Do it"),
    )
    model = AsyncMock(return_value=PosedPick(kind="solve", message=2, problem=_CAR))
    with patch.object(posed_read, "pick_posed", model):
        posed = await read_posed(Settings(), "Do it", reads_window(request))
    assert posed == Posed(problem=_CAR, reply=_POSED_CHAT[1][1])
    assert model.await_args is not None
    assert "6 m/s." not in model.await_args.args[2]


@pytest.mark.asyncio
async def test_a_pool_that_gives_up_reads_nothing_and_keeps_the_turns_readings() -> None:
    """The structural look for a claimed line runs aside: a pool that gives up never
    declines the turn's own readings, so its verified solve is kept."""
    from app.core import readings

    readings.begin_turn()
    typed = [("user", _COULOMB), ("assistant", "**Answer** 2.16 \u00d7 10\u2079 N")]
    model = AsyncMock(return_value=PosedPick(kind="solve", message=1, problem=_COULOMB))
    with (
        patch("app.core.sympy_executor.run_sympy", AsyncMock(side_effect=TimeoutError)),
        patch.object(posed_read, "pick_posed", model),
    ):
        assert await read_posed(Settings(), _REPEAT, _rows(typed), claimed="physics") is None
    model.assert_not_awaited()
    assert not readings.readings_declined()


@pytest.mark.asyncio
async def test_a_line_with_new_values_read_as_solve_is_none() -> None:
    """Question 9 read as "solve question 8" showed question 8's 2.16e9 N card under it
    (Gemini, PR #2482): a line that states values its problem does not, or that a subject
    claims, only changes the asked turn's problem."""
    typed = [("user", _COULOMB), ("assistant", "**Answer** 2.16 \u00d7 10\u2079 N")]
    solve = PosedPick(kind="solve", message=1, problem=_COULOMB)
    model = AsyncMock(return_value=solve)
    with patch.object(posed_read, "pick_posed", model):
        assert await read_posed(Settings(), _REPEAT, _rows(typed), claimed="physics") is None
        assert await read_posed(Settings(), "What if it were 4.0 m?", _rows(typed)) is None
    # An earlier exchange's problem is no change of the asked turn's.
    earlier = [
        ("user", _COULOMB),
        ("assistant", "**Answer** 2.16 \u00d7 10\u2079 N"),
        ("user", "Thanks! Why so large?"),
        ("assistant", "A coulomb is a huge unit."),
    ]
    change = PosedPick(
        kind="change", message=1, problem=_COULOMB, changes=[_change("5.0 m", "4.0 m")]
    )
    with patch.object(posed_read, "pick_posed", AsyncMock(return_value=change)):
        assert await read_posed(Settings(), "What if it were 4.0 m?", _rows(earlier)) is None


@pytest.mark.asyncio
async def test_a_read_for_no_subject_is_not_the_claimed_subjects() -> None:
    """The kept read was keyed by the line and chat only: a None kept for no subject was
    served to the physics caller (Gemini, PR #2482)."""
    from app.core.readings import begin_turn

    typed = [("user", _COULOMB), ("assistant", "**Answer** 2.16 \u00d7 10\u2079 N")]
    pick = PosedPick(
        kind="change",
        message=1,
        problem=_COULOMB,
        changes=[_change("3.0 C", "3.0 pC"), _change("2.0 C", "2.0 \u00b5C")],
    )
    begin_turn()
    with patch.object(posed_read, "pick_posed", AsyncMock(return_value=pick)):
        assert await posed_read.posed_for_turn(Settings(), _REPEAT, _rows(typed)) is None
        claimed = await posed_read.posed_for_turn(
            Settings(), _REPEAT, _rows(typed), claimed="physics"
        )
    assert claimed is not None and claimed.changed


@pytest.mark.parametrize(
    ("line", "new"),
    [
        # A value read with its unit: 20 minutes is no 20 seconds.
        ("What if it took 20 minutes?", True),
        # An item's number states no value.
        ("Solve 1", False),
        ("Do question 2", False),
        ("What if it took 20 seconds?", False),
    ],
)
def test_a_new_value_is_read_with_its_unit_and_an_item_number_is_none(line: str, new: bool) -> None:
    """Bare numbers missed "20 minutes" after "20 seconds" (a misread solve gave 6 m/s)
    and counted "Solve 1" as a value (Gemini, PR #2482)."""
    assert posed_read.states_new_values(line, _CAR) is new


@pytest.mark.parametrize(
    ("line", "problem", "new"),
    [
        # A second 3 is a new number: counted as a multiset.
        ("What if it were 3x + 3 = 7?", "Solve 2x + 3 = 7", True),
        ("What if it were 2x + 3 = 7?", "Solve 2x + 3 = 7", False),
    ],
)
def test_a_repeated_number_the_problem_writes_once_is_new(
    line: str, problem: str, new: bool
) -> None:
    """ "3x + 3 = 7" after "2x + 3 = 7" read as no new value (Gemini, PR #2482)."""
    assert posed_read.states_new_values(line, problem) is new


@pytest.mark.asyncio
async def test_a_solve_that_asks_something_new_is_no_solve() -> None:
    """Live (2026-11-20): "Now find the length of its diagonal" after a rectangle's area was
    read as "solve" and answered the area again, verified. A solve the read says names a
    new thing to find is none; the same solve asking only for the answer stands."""
    problem = "A rectangle is 8 cm long and 6 cm wide. Find its area."
    chat = [("user", problem), ("assistant", "A = 8 × 6 = 48 cm²")]
    line = "Now find the length of its diagonal."
    new = PosedPick(kind="solve", message=1, problem=problem, new_ask=True)
    assert (await _read(line, new, chat))[0] is None
    same = PosedPick(kind="solve", message=1, problem=problem, new_ask=False)
    posed = (await _read("Now give me the final answer.", same, chat))[0]
    assert posed is not None and posed.problem == problem


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("new", "expected"),
    [("-1x", ("2", "-1")), ("-1y", ("2x", None)), ("-10x", ("2x", None)), ("1x", ("2x", None))],
)
async def test_an_unchanged_symbol_may_be_left_out_of_the_value(
    new: str, expected: tuple[str, str | None]
) -> None:
    problem = "Graph y = 2x + 3."
    line = "Change the slope to -1 and redraw."
    read = PosedPick(kind="change", message=1, problem=problem, changes=[_change("2x", new)])
    with patch.object(posed_read, "pick_posed", AsyncMock(return_value=read)):
        picked = await read_posed(
            Settings(), line, _rows([("user", problem), ("assistant", "Graph")])
        )
    assert picked and picked.changes == (expected,)
