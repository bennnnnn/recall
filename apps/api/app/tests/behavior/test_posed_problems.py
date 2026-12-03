"""A problem the assistant posed is solved as the same problem typed (``chat.decision.posed_read``).

The owner's chat (2026-11-10): typed, "A car travels 120 meters in 20 seconds. What is its
speed?" got the physics solver's Given / Required / formula / substitution and a verified
card; "Do it" after the assistant posed that question got "Answer: 6 meters per second".
Each line below, after the posed question, must decide what the typed question decides:
the same solver, the same operation, verified, and the same reply.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.services.subjects.registry import SubjectName, subject_adapter
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.decisions import decision_record
from app.tests.behavior.harness import Route, route_case

_POSED = (
    (
        "physics",
        "A car travels 120 meters in 20 seconds. What is its speed?",
        "Give me physics question for grade 7th",
        "A car travels **120 meters in 20 seconds**. What is its speed? \U0001f697",
    ),
    (
        "chemistry",
        "How many moles are in 36 g of water (H2O)?",
        "Give me a chemistry practice question",
        "How many moles are in 36 g of water (H2O)? Give it a go!",
    ),
    (
        "math",
        "Solve for x: 3x + 5 = 20.",
        "Give me a maths practice problem",
        "Solve for x: 3x + 5 = 20. Give it a try!",
    ),
)
_LINES = ("Do it", "solve it", "How", "Step by step", "what's the answer")


async def _route(prompt: str, **kwargs: Any) -> Route:
    return await route_case(Case("posed", "physics", prompt, Expect(), "", **kwargs))


@pytest.mark.asyncio
@pytest.mark.parametrize(("subject", "question", "ask", "posed"), _POSED)
@pytest.mark.parametrize("line", _LINES)
async def test_posed_problem_solved_as_typed(
    subject: str, question: str, ask: str, posed: str, line: str, thread_sympy_executor: None
) -> None:
    typed = await _route(question)
    followed = await _route(line, history=(("user", ask), ("assistant", posed)), posed=question)
    assert typed.solved and typed.instant == "solver", subject
    assert decision_record(followed)["solver"] == decision_record(typed)["solver"]
    assert followed.verified_answer == typed.verified_answer
    assert followed.instant_text == typed.instant_text


_CARNOT = "max (Carnot) efficiency of a heat engine working between 500 K and 300 K?"
_WATER = "how much water if 3.0 g of hydrogen and 16.0 g of oxygen react"
_CAR = "A car travels 120 meters in 20 seconds. What is its speed?"
_BALL = "A 2 kg ball moves at 3 m/s. What is its kinetic energy?"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "line", "change", "typed"),
    [
        (
            _CARNOT,
            "What if $T_C = 200\\,\\mathrm{K}$?",
            ("300 K", "200 K"),
            "max (Carnot) efficiency of a heat engine working between 500 K and 200 K?",
        ),
        (
            _WATER,
            "What if O\u2082 mass was 32.0 g?",
            ("16.0 g of oxygen", "32.0 g"),
            "how much water if 3.0 g of hydrogen and 32.0 g of oxygen react",
        ),
        # The read names the wrong given: the new value's unit says which one changes, so
        # "10 seconds" is the time, never the 120 meters, and "5 m/s" the speed, never the
        # 2 kg (the review of aef64c847 found both accepted as written).
        (
            _CAR,
            "What if it took 10 seconds?",
            ("120 meters", "10 seconds"),
            "A car travels 120 meters in 10 seconds. What is its speed?",
        ),
        (
            _BALL,
            "And if the speed was 5 m/s instead?",
            ("2 kg", "5 m/s"),
            "A 2 kg ball moves at 5 m/s. What is its kinetic energy?",
        ),
    ],
)
async def test_a_named_change_is_solved_as_the_problem_typed_with_it(
    question: str, line: str, change: tuple[str, str], typed: str, thread_sympy_executor: None
) -> None:
    """A tapped follow-up question changes one value: the server puts it in place of the
    given of its kind and the problem is solved as the user would have typed it."""
    expected = await _route(typed)
    followed = await _route(
        line,
        history=(("user", question), ("assistant", "**Answer** worked above.")),
        posed=question,
        posed_changes=(change,),
    )
    assert expected.solved
    assert followed.verified_answer == expected.verified_answer
    assert decision_record(followed)["solver"] == decision_record(expected)["solver"]


@pytest.mark.parametrize(
    ("subject", "problem", "given", "new"),
    [
        # No given of the new value's kind, or two the read's quote does not tell apart.
        ("physics", _CAR, "the time", "10 kg"),
        ("physics", _CARNOT, "the cold one", "200 K"),
        # A value tacked on that no given of the problem holds ("if M was 50 g/mol").
        ("chemistry", "What is the mass of 3.5 mol of H2SO4 in grams", "molar mass", "50 g/mol"),
        # An expression the problem does not write once.
        ("math", "solve x^2 + x^2 = 8", "x^2", "x^3"),
        ("math", "solve 2x + 3 = 7", "2x + 3 = 7", "5"),
    ],
)
def test_a_change_no_subject_puts_in_place_exactly_is_none(
    subject: SubjectName, problem: str, given: str, new: str
) -> None:
    assert subject_adapter(subject).followups.changed_problem(problem, [(given, new)]) is None


@pytest.mark.asyncio
async def test_without_a_read_the_posed_problem_is_not_guessed(thread_sympy_executor: None) -> None:
    """No model, no read: "Do it" is the model's to answer, as before."""
    history = (("user", _POSED[0][2]), ("assistant", _POSED[0][3]))
    assert not (await _route("Do it", history=history)).solved


@pytest.mark.parametrize(
    ("line", "history"),
    [
        ("thanks", (("user", _POSED[0][2]), ("assistant", _POSED[0][3]))),
        ("ok", (("user", _POSED[0][2]), ("assistant", _POSED[0][3]))),
        # A reader claims it: the car's time changed, no read needed.
        ("What if it took 10 s?", (("user", _CAR), ("assistant", "**Answer** 6 m/s"))),
        # Its own problem.
        (
            "A train goes 300 m in 15 s. What is its speed?",
            (("user", _CAR), ("assistant", "6 m/s")),
        ),
    ],
)
@pytest.mark.asyncio
async def test_a_line_the_turn_answers_without_the_read_makes_no_model_call(
    line: str, history: tuple[tuple[str, str], ...], thread_sympy_executor: None
) -> None:
    """The re-review of 35970e984: the read started on nearly every short line after a
    reply. It now runs only where it decides the turn."""
    from unittest.mock import AsyncMock, patch

    from app.modules.chat.decision import posed_read

    model = AsyncMock(return_value=None)
    with patch.object(posed_read, "pick_posed", model):
        await _route(line, history=history)
    model.assert_not_awaited()


@pytest.mark.asyncio
async def test_do_it_after_a_posed_problem_makes_the_model_call(
    thread_sympy_executor: None,
) -> None:
    from unittest.mock import AsyncMock, patch

    from app.modules.chat.decision import posed_read

    model = AsyncMock(return_value=None)
    with patch.object(posed_read, "pick_posed", model):
        await _route("Do it", history=(("user", _POSED[0][2]), ("assistant", _POSED[0][3])))
    model.assert_awaited_once()


_OHM = "A 4 ohm resistor is connected to a 12 V battery. What is the current?"


@pytest.mark.parametrize(
    ("question", "line", "change"),
    [
        (_CAR, "What if it took 5 s longer?", ("20 seconds", "5 s")),
        (_BALL, "What if it was 10 m/s faster?", ("3 m/s", "10 m/s")),
        (_OHM, "add another 4 ohm", ("4 ohm", "4 ohm")),
    ],
)
@pytest.mark.asyncio
async def test_a_change_that_adds_to_a_given_is_no_solve(
    question: str, line: str, change: tuple[str, str], thread_sympy_executor: None
) -> None:
    """PR #2407 review: "5 s longer" set the time to 5 s, a verified 24 m/s where 120 m in
    25 s is 4.8 m/s. A relative change is declined, as the typed path declines it."""
    followed = await _route(
        line,
        history=(("user", question), ("assistant", "**Answer** worked above.")),
        posed=question,
        posed_changes=(change,),
    )
    assert not followed.solved, followed.verified_answer


_COULOMB = (
    "8. Two point charges, one of 3.0 C and the other of 2.0 C, are placed 5.0 m apart. "
    "Calculate the force which acts between them. (Take 1/(4πε₀) to be "
    "9.0 × 10⁹ N m²/C².)"
)
_REPEAT = (
    "9. The answer to question 8 is an enormous force – a coulomb is a huge unit for "
    "static charge, and we do not normally encounter point charges of anything like that "
    "size. Repeat the calculation but this time take the charges as 3.0 pC (p = pico- = "
    "× 10⁻¹²) and 2.0 μC."
)


@pytest.mark.asyncio
async def test_a_textbook_repeat_with_new_charges_is_the_problem_typed_with_them(
    thread_sympy_executor: None,
) -> None:
    """The owner's chat (2026-11-16): question 9 changed both charges of question 8, in pico-
    and micro-coulombs, and its reply worked them out with no check. The read names both
    changes; the server puts each in place, keeping the stated constant, and solves it."""
    typed = await _route(_COULOMB.replace("3.0 C", "3.0 pC").replace("2.0 C", "2.0 μC"))
    followed = await _route(
        _REPEAT,
        history=(("user", _COULOMB), ("assistant", "**Answer** $2.16 \\times 10^{9}$ N")),
        posed=_COULOMB,
        posed_changes=(("3.0 C", "3.0 pC"), ("2.0 C", "2.0 µC")),
    )
    assert typed.solved and followed.solved
    assert followed.verified_answer == typed.verified_answer
    assert "2.16" in (followed.verified_answer or "") and "-9" in (followed.verified_answer or "")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "line", "changes"),
    [
        # The read named one change of the two the line makes: never a charge the user
        # did not give (review of feat/field-lines).
        (_COULOMB, _REPEAT, (("3.0 C", "3.0 pC"),)),
        # Two equal new values and one named change: each stated value takes its own change,
        # one to one, so the 2.0 C is never kept beside them (PR #2482 review).
        (
            _COULOMB,
            "Repeat the calculation taking the charges as 3.0 pC and 3.0 pC.",
            (("3.0 C", "3.0 pC"),),
        ),
        # A new question, not a change: its own values and its own ask.
        (
            _BALL,
            "What is the momentum of a 5 kg ball moving at 3 m/s in the same direction?",
            (("2 kg", "5 kg"),),
        ),
    ],
)
async def test_a_change_that_does_not_stand_for_the_whole_line_is_no_solve(
    question: str, line: str, changes: tuple[tuple[str, str], ...], thread_sympy_executor: None
) -> None:
    followed = await _route(
        line,
        history=(("user", question), ("assistant", "**Answer** worked above.")),
        posed=question,
        posed_changes=changes,
    )
    earlier = decision_record(await _route(question))["solver"]
    # Either nothing is verified, or the line's own question is: never the earlier one.
    assert not followed.solved or decision_record(followed)["solver"] != earlier


@pytest.mark.asyncio
async def test_two_changes_are_found_in_the_problem_as_stated(thread_sympy_executor: None) -> None:
    """ "Take the charges as 2.0 C and 3.0 C" swaps them: the second change is found in the
    problem as stated, never in the text the first one already edited."""
    swapped = _COULOMB.replace("3.0 C", "@").replace("2.0 C", "3.0 C").replace("@", "2.0 C")
    typed = await _route(swapped)
    followed = await _route(
        "Take the charges as 2.0 C and 3.0 C.",
        history=(("user", _COULOMB), ("assistant", "**Answer** worked above.")),
        posed=_COULOMB,
        posed_changes=(("3.0 C", "2.0 C"), ("2.0 C", "3.0 C")),
    )
    assert typed.solved and followed.solved
    assert followed.verified_answer == typed.verified_answer


def test_two_givens_of_one_number_are_told_apart_by_their_size() -> None:
    """ "3.0 μC and 3.0 nC" share a number: a change that names "3.0 nC" is the nano one, by
    its size, never refused for the shared number (PR #2482 re-review)."""
    problem = (
        "Two point charges, one of 3.0 \u03bcC and the other of 3.0 nC, are placed 5.0 m "
        "apart. Calculate the force between them."
    )
    changed = subject_adapter("physics").followups.changed_problem(
        problem, [("3.0 \u03bcC", "4.0 pC"), ("3.0 nC", "5.0 \u03bcC")]
    )
    assert changed == problem.replace("3.0 \u03bcC", "4.0 pC").replace("3.0 nC", "5.0 \u03bcC")


def test_a_line_with_a_quantity_the_problem_lacks_is_no_rewrite() -> None:
    """ "What if it's thrown downward at 10 m/s from 45 m?" after a drop from 20 m: a read
    of only 20 m -> 45 m verified 3.03 s for a throw that lands in 2.19 s (Gemini, PR
    #2482). Every value the line states must be a change, and a speed the drop never had
    makes it another problem."""
    followups = subject_adapter("physics").followups
    problem = "A ball is dropped from 20 m. How long until it hits the ground?"
    line = "What if it's thrown downward at 10 m/s from 45 m?"
    rewritten = followups.changed_problem(problem, [("20 m", "45 m")])
    assert rewritten is not None
    assert not followups.takes_every_change(problem, rewritten, line, ["45 m"])
    # The same height alone is a change of the drop.
    alone = "What if it were dropped from 45 m?"
    assert followups.takes_every_change(problem, rewritten, alone, ["45 m"])


def test_one_change_never_rewrites_a_value_several_bodies_share() -> None:
    """ "Two identical 4 Ω resistors and a 6 Ω resistor": a change of 4 Ω would rewrite
    both resistors (Gemini, PR #2482). The count is read in the value's own phrase, so the
    6 Ω resistor beside them stays changeable, and "one of 3.0 C and the other of 2.0 C"
    still gives each charge its own value."""
    from app.modules.physics.givens import PHYSICS_UNITS
    from app.services.law_binding.fit import read_givens
    from app.services.stem.scaled_followup import counted

    problem = (
        "Two identical 4 Ω resistors and a 6 Ω resistor are connected in series to "
        "a 14 V battery. What is the current?"
    )
    four, six = [g for g in read_givens(problem, PHYSICS_UNITS) if g.unit == "Ω"]
    assert counted(problem, four, [four, six])
    assert not counted(problem, six, [four, six])
    charges = (
        "Two point charges, one of 3.0 C and the other of 2.0 C, are placed 5.0 m apart. "
        "Calculate the force."
    )
    first, second = [g for g in read_givens(charges, PHYSICS_UNITS) if g.unit == "C"]
    assert not counted(charges, first, [first, second])


def test_a_pure_number_the_line_states_must_be_a_change_too() -> None:
    """ "Repeat the calculation for diamond (n = 2.42) at 45°" took a rewrite that kept
    n = 1.5 (Gemini, PR #2490): a decimal pure number is a value the rewrite must take."""
    followups = subject_adapter("physics").followups
    problem = (
        "Light passes from air into glass (n = 1.5) at an angle of incidence of 30 degrees. "
        "Find the angle of refraction."
    )
    rewritten = followups.changed_problem(problem, [("30 degrees", "45 degrees")])
    assert rewritten is not None
    line = "Repeat the calculation for diamond (n = 2.42) at 45 degrees."
    assert not followups.takes_every_change(problem, rewritten, line, ["45 degrees"])


def test_a_group_count_is_shared_only_by_the_one_value_after_it() -> None:
    """ "Two identical point charges, with a charge of 3.0 μC": the comma split the count
    from its value, so one change made both 6.0 μC and the force came out 2x wrong; "two
    point charges of 3.0 C and 2.0 C" counted "two" as sharing 3.0 C (Gemini, PR #2482)."""
    from app.modules.physics.givens import PHYSICS_UNITS
    from app.services.law_binding.fit import read_givens
    from app.services.stem.scaled_followup import counted

    def counts(problem: str, unit: str) -> list[bool]:
        kind = [g for g in read_givens(problem, PHYSICS_UNITS) if g.unit == unit]
        return [counted(problem, given, kind) for given in kind]

    shared = (
        "Two identical point charges, with a charge of 3.0 \u03bcC, are 0.5 m apart. "
        "Calculate the force."
    )
    assert counts(shared, "\u03bcC") == [True]
    assert counts("Two point charges of 3.0 C and 2.0 C are 5.0 m apart.", "C") == [False, False]


@pytest.mark.parametrize(
    ("problem", "line", "changes"),
    [
        # An integer index the problem gives, changed with the angle: both must be taken.
        (
            "Light passes from air into a medium (n = 2) at an angle of incidence of 30 "
            "degrees. Find the angle of refraction.",
            "What if n = 1.5 and the angle is 45 degrees?",
            ["45 degrees"],
        ),
        # An integer index the line gives, after a decimal one.
        (
            "Light passes from air into glass (n = 1.5) at an angle of incidence of 30 "
            "degrees. Find the angle of refraction.",
            "What if n = 3 and the angle is 45 degrees?",
            ["45 degrees"],
        ),
    ],
)
def test_an_integer_assigned_to_a_symbol_is_a_value_a_change_must_take(
    problem: str, line: str, changes: list[str]
) -> None:
    """ "n = 2" and "n = 3" were invisible (only a decimal counted), so a read naming only
    the angle certified the old index (Gemini, PR #2482)."""
    followups = subject_adapter("physics").followups
    rewritten = followups.changed_problem(problem, [("30 degrees", "45 degrees")])
    assert rewritten is not None
    assert not followups.takes_every_change(problem, rewritten, line, changes)
    assert followups.states_new(problem, line)
    # An item's number is no value: "Solve question 2" states nothing new.
    assert not followups.states_new(problem, "Solve question 2 the same way.")


def test_a_maths_change_must_take_every_number_the_line_writes() -> None:
    """ "What if it were 5x + 3 = 13?" read as only 2x -> 5x was certified as 5x + 3 = 7
    (Gemini, PR #2482): maths now holds the rewrite to every number the line writes."""
    followups = subject_adapter("math").followups
    problem = "Solve 2x + 3 = 7"
    line = "What if it were 5x + 3 = 13?"
    assert not followups.takes_every_change(problem, "Solve 5x + 3 = 7", line, ["5x"])
    assert followups.takes_every_change(problem, "Solve 5x + 3 = 13", line, ["5x", "13"])


def test_a_new_ask_of_the_same_dimension_is_no_rewrite_that_keeps_the_old_one() -> None:
    """ "Repeat with a 60 m cliff and 25 m/s, and find the maximum height above the ground"
    after "find its horizontal range": the rewrite still asked for the range (a length too),
    and 109.9 m was certified as the height (Gemini, PR #2490)."""
    followups = subject_adapter("physics").followups
    problem = (
        "A stone is thrown from the top of a 45 m high cliff with a speed of 20 m/s at 30 "
        "degrees above the horizontal. Find its horizontal range."
    )
    rewritten = followups.changed_problem(problem, [("45 m", "60 m"), ("20 m/s", "25 m/s")])
    assert rewritten is not None
    new_ask = "Repeat with a 60 m cliff and 25 m/s, and find the maximum height above the ground."
    assert not followups.takes_every_change(problem, rewritten, new_ask, ["60 m", "25 m/s"])
    same_ask = "Repeat with a 60 m cliff and 25 m/s and find the range."
    assert followups.takes_every_change(problem, rewritten, same_ask, ["60 m", "25 m/s"])


@pytest.mark.asyncio
async def test_a_changed_problem_keeps_the_users_own_asks(thread_sympy_executor: None) -> None:
    """ "...3.0 pC and 2.0 μC. Give the answer in nN and explain why it is so small.": the
    rewrite took the line's place, so the unit and the question of its own were lost and
    the instant card answered in newtons (Gemini, PR #2482). The line stays the turn's: the
    changed problem is solved as the subject's follow-up, and no instant card answers."""
    line = _REPEAT.replace(
        "and 2.0 μC.", "and 2.0 μC. Give the answer in nN and explain why it is so small."
    )
    followed = await _route(
        line,
        history=(("user", _COULOMB), ("assistant", "**Answer** $2.16 \\times 10^{9}$ N")),
        posed=_COULOMB,
        posed_changes=(("3.0 C", "3.0 pC"), ("2.0 C", "2.0 µC")),
    )
    assert followed.solved
    assert "-9" in (followed.verified_answer or "")
    assert not followed.instant_text


@pytest.mark.parametrize(
    "line",
    [
        "Repeat the calculation taking the charges as 3.0 pC and 2 × 10⁻⁶ C.",
        "Repeat with charges $3.0\\,\\mathrm{pC}$ and $2 \\times 10^{-6}\\,\\mathrm{C}$.",
    ],
)
def test_a_value_in_scientific_notation_is_one_the_rewrite_must_take(line: str) -> None:
    """ "2 x 10^-6 C" in superscripts or LaTeX was no value at all, so a read naming only
    3.0 C -> 3.0 pC kept the 2.0 C and certified a force 10^6 too large (Gemini, PR #2482)."""
    followups = subject_adapter("physics").followups
    rewritten = followups.changed_problem(_COULOMB, [("3.0 C", "3.0 pC")])
    assert rewritten is not None
    assert not followups.takes_every_change(_COULOMB, rewritten, line, ["3.0 pC"])


def test_a_problem_in_scientific_notation_reads_each_of_its_values() -> None:
    """ "A charge of 3.0 x 10^-6 C ... a charge of 2.0 μC": the prior's first charge was
    unread, so "the first charge was 5.0 μC" changed the only charge it read, the second."""
    followups = subject_adapter("physics").followups
    problem = (
        "A charge of 3.0 × 10⁻⁶ C is 5.0 m from a charge of 2.0 μC. "
        "Calculate the force between them."
    )
    assert followups.changed_problem(problem, [(None, "5.0 μC")]) is None


def test_a_clause_with_no_value_of_the_kind_ends_no_counted_group() -> None:
    """ "Two identical point charges, a distance of 0.5 m apart, have a charge of 3.0 μC":
    the clause gives a length, no charge, so the 3.0 μC is still both charges' (Gemini, PR
    #2482); "and two identical 6 Ω resistors" starts a group of its own."""
    from app.modules.physics.givens import PHYSICS_UNITS
    from app.services.law_binding.fit import read_givens
    from app.services.stem.scaled_followup import counted

    def counts(problem: str, unit: str) -> list[bool]:
        kind = [g for g in read_givens(problem, PHYSICS_UNITS) if g.unit == unit]
        return [counted(problem, given, kind) for given in kind]

    apart = (
        "Two identical point charges, a distance of 0.5 m apart, have a charge of 3.0 μC. "
        "Calculate the force between them."
    )
    assert counts(apart, "μC") == [True]
    pairs = "Two identical 4 Ω resistors and two identical 6 Ω resistors are in series."
    assert counts(pairs, "Ω") == [True, True]


@pytest.mark.parametrize(
    ("line", "problem", "news", "only"),
    [
        # A medium the problem did not have: the vacuum answer would be 80x off.
        (
            "Repeat the calculation in water taking the charges as 3.0 pC and 2.0 μC",
            _COULOMB,
            ["3.0 pC", "2.0 μC"],
            False,
        ),
        # A unit and an ask of its own, in one sentence.
        (
            "Repeat the calculation taking the charges as 3.0 pC and 2.0 μC, giving the "
            "answer in nN and explaining why it is so small",
            _COULOMB,
            ["3.0 pC", "2.0 μC"],
            False,
        ),
        # Only the change: the problem as typed, and its card (the battery's tapped chip).
        ("What if $T_C = 200\\,\\mathrm{K}$?", _CARNOT, ["200 K"], True),
    ],
)
def test_a_line_is_the_problem_as_typed_only_when_it_says_nothing_but_the_change(
    line: str, problem: str, news: list[str], only: bool
) -> None:
    """A one-sentence line that said more than the change took the rewrite in its place
    (Gemini, PR #2482): "in water" certified the vacuum force. The line is the problem as
    typed only when, its changed values taken out, every content word left is the
    problem's own."""
    from app.modules.chat.turn_prep.followups import _only_the_change

    assert _only_the_change(line, problem, news) is only


def test_a_sharing_word_on_the_value_counts_it_whatever_follows() -> None:
    """ "Two identical 4 Ω resistors are connected in series with a 6 Ω resistor": "one of
    them was 10 Ω" rewrote both 4 Ω and certified 20/26 A (Gemini, PR #2482)."""
    from app.modules.physics.givens import PHYSICS_UNITS
    from app.services.law_binding.fit import read_givens
    from app.services.stem.scaled_followup import counted

    problem = (
        "Two identical 4 Ω resistors are connected in series with a 6 Ω resistor "
        "and a 20 V battery. What is the current?"
    )
    kind = [g for g in read_givens(problem, PHYSICS_UNITS) if g.unit == "Ω"]
    assert [counted(problem, given, kind) for given in kind] == [True, False]


_REFRACTION = (
    "Light passes from air into glass of refractive index n = 1.5 at an angle of incidence "
    "of 30°. Find the angle of refraction."
)


@pytest.mark.parametrize(
    "line",
    [
        # "is 2" is no assignment and no decimal, so no value was read for it.
        "What if the refractive index is 2 and the angle is 45 degrees?",
        # A relative change the rewrite of the angle never applied.
        "What if the angle is 45° and the refractive index is doubled?",
    ],
)
def test_a_number_or_relative_change_the_rewrite_lacks_is_no_rewrite(line: str) -> None:
    """After the n = 1.5 refraction question, a read of only the angle certified the old
    index (Gemini, PR #2482): every number the line writes must be in the rewrite, and a
    relative change ("doubled", "halved") declines."""
    followups = subject_adapter("physics").followups
    rewritten = followups.changed_problem(_REFRACTION, [("30°", "45°")])
    assert rewritten is not None
    assert not followups.takes_every_change(_REFRACTION, rewritten, line, ["45°"])
    assert followups.takes_every_change(
        _REFRACTION, rewritten, "What if the angle is 45°?", ["45°"]
    )


@pytest.mark.parametrize(
    ("line", "problem"),
    [
        (
            "What if it were 5 m/s without air resistance?",
            "A 2 kg ball is thrown up at 3 m/s with air resistance. Find its height.",
        ),
        (
            "What if it were 5 m/s and frictionless?",
            "A 2 kg block slides at 3 m/s on a floor with friction. Find its deceleration.",
        ),
    ],
)
def test_a_word_the_problem_only_shares_a_stem_with_is_a_new_setup(line: str, problem: str) -> None:
    """ "without" is no "with" and "frictionless" no "friction": a line naming the opposite
    setup is never served the changed problem's instant card (Gemini, PR #2482)."""
    from app.modules.chat.turn_prep.followups import _only_the_change

    assert not _only_the_change(line, problem, ["5 m/s"])
    assert _only_the_change("What if it were 5 m/s?", problem, ["5 m/s"])


@pytest.mark.parametrize("new", ["2 × 10⁻⁶ C", "2e-6 C"])
def test_a_change_read_in_either_scientific_spelling_is_taken(new: str) -> None:
    """A read that copies "2 x 10^-6 C" as the line writes it, or folds it to "2e-6 C", is
    one change of the 2.0 C (Gemini, PR #2482): both readers fold scientific notation."""
    from app.modules.chat.decision.posed_read import _line_value

    line = "Repeat the calculation taking the charges as 3.0 pC and 2 × 10⁻⁶ C."
    assert _line_value(line, new) == new
    followups = subject_adapter("physics").followups
    rewritten = followups.changed_problem(_COULOMB, [("3.0 C", "3.0 pC"), ("2.0 C", new)])
    assert rewritten is not None
    assert followups.takes_every_change(_COULOMB, rewritten, line, ["3.0 pC", new])


_CLIFF = (
    "A ball is thrown from a 45 m high cliff at 20 m/s at 30 degrees above the horizontal. "
    "Find its horizontal range{also}."
)


@pytest.mark.parametrize(
    ("problem", "line"),
    [
        # The line asks less than the rewrite: it would certify the range too.
        (
            _CLIFF.format(also=" and maximum height"),
            "Repeat with 25 m/s and find the maximum height.",
        ),
        # The line asks more than the rewrite: the height would go unanswered.
        (
            _CLIFF.format(also=""),
            "Repeat with 25 m/s and find the horizontal range and maximum height.",
        ),
    ],
)
def test_a_line_that_asks_by_name_asks_exactly_what_the_rewrite_asks(
    problem: str, line: str
) -> None:
    """ "Find the maximum height" after "its horizontal range and maximum height" matched
    by substring and dimension, and the rewrite still asked for the range (Gemini, PR
    #2490). Whole names are compared both ways; the same asks still pass."""
    followups = subject_adapter("physics").followups
    rewritten = followups.changed_problem(problem, [("20 m/s", "25 m/s")])
    assert rewritten is not None
    assert not followups.takes_every_change(problem, rewritten, line, ["25 m/s"])
    same = "Repeat with 25 m/s and find the horizontal range" + (
        " and maximum height." if "maximum height" in problem else "."
    )
    assert followups.takes_every_change(problem, rewritten, same, ["25 m/s"])
