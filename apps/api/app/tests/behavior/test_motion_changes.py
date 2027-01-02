"""The model may quote the new time correctly while dropping a change in motion."""

import pytest

from app.modules.physics.followup import _changes_motion
from app.modules.physics.motion import read_motion
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import route_case

_STEADY = "A car travels at a constant speed of 20 m/s for 5 seconds. How far does it travel?"


@pytest.mark.asyncio
@pytest.mark.parametrize("read_change", [False, True])
@pytest.mark.parametrize(
    "line",
    [
        "What if it takes 10 s to stop instead?",
        "What if it starts from rest and accelerates for 10 s?",
        "What if it reverses after 10 s?",
        "What if it brakes for 10 s?",
        "What if it speeds up for 10 s?",
    ],
)
async def test_a_time_edit_cannot_keep_the_old_motion(
    line: str, read_change: bool, thread_sympy_executor: None
) -> None:
    case = Case(
        "motion-change",
        "physics",
        line,
        Expect(),
        "",
        history=(("user", _STEADY), ("assistant", "**Answer** 100 m")),
        posed=_STEADY if read_change else None,
        posed_changes=(("5 seconds", "10 s"),) if read_change else (),
    )
    route = await route_case(case)
    assert not route.solved
    assert not route.verified_answer


@pytest.mark.asyncio
async def test_only_changing_duration_keeps_the_solution(thread_sympy_executor: None) -> None:
    case = Case(
        "time-change",
        "physics",
        "What if it travels for 10 s instead?",
        Expect(),
        "",
        history=(("user", _STEADY), ("assistant", "**Answer** 100 m")),
        posed=_STEADY,
        posed_changes=(("5 seconds", "10 s"),),
    )
    route = await route_case(case)
    assert route.solved
    assert "200" in str(route.verified_answer)


_BRAKING = "A car moving at 20 m/s decelerates at 2 m/s^2 for 5 s. How far does it travel?"


@pytest.mark.asyncio
@pytest.mark.parametrize("read_change", [False, True])
@pytest.mark.parametrize(
    ("line", "new", "answer"),
    [
        # 20 * 5 + 3 * 25 / 2 = 137.5 m; swapped into "decelerates", it was checked as 62.5 m.
        ("What if it accelerates at 3 m/s^2 instead?", "3 m/s^2", None),
        ("What if it accelerates at 3 m/s^2 instead of braking?", "3 m/s^2", None),
        ("What if the acceleration is +3 m/s^2?", "3 m/s^2", None),
        ("And if it travels at a constant speed for 3 s instead?", "3 s", None),
        ("What if it decelerates at 3 m/s^2 instead?", "3 m/s^2", "62.5"),
    ],
)
async def test_a_braking_problem_never_takes_a_speeding_up_number(
    line: str, new: str, answer: str | None, read_change: bool, thread_sympy_executor: None
) -> None:
    case = Case(
        "braking-change",
        "physics",
        line,
        Expect(),
        "",
        history=(("user", _BRAKING), ("assistant", "**Answer** 75 m")),
        posed=_BRAKING if read_change else None,
        posed_changes=(("2 m/s^2", new),) if read_change else (),
    )
    route = await route_case(case)
    if answer is None:
        assert not route.solved
        assert not route.verified_answer
    else:
        assert answer in str(route.verified_answer)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("problem", "line", "answer"),
    [
        # 20 * 5 - 4 * 25 / 2 = 50 m. The noun names what a braking body has too.
        (_BRAKING, "What if the acceleration doubled?", "50"),
        (
            "A car traveling at 25 m/s brakes and stops in 5 s. How far does it travel?",
            "what about the acceleration?",
            "-5",
        ),
        (
            "A train moving at 25 m/s comes to a stop in 10 s. How far does it travel?",
            "what about the deceleration?",
            "2.5",
        ),
    ],
)
async def test_naming_the_acceleration_is_no_speeding_up(
    problem: str, line: str, answer: str, thread_sympy_executor: None
) -> None:
    case = Case(
        "braking-acceleration",
        "physics",
        line,
        Expect(),
        "",
        history=(("user", problem), ("assistant", "**Answer** 75 m")),
    )
    route = await route_case(case)
    assert answer in str(route.verified_answer).replace("\u2212", "-")


@pytest.mark.parametrize("line", ["it is speeding up for 10 s", "it sped up for 10 s"])
def test_speeding_up_is_a_change_of_speed(line: str) -> None:
    assert read_motion(line).changes_speed


def test_a_stopping_body_told_to_speed_up_is_another_motion() -> None:
    stop = "A train moving at 25 m/s comes to a stop in 10 s. How far does it travel?"
    assert _changes_motion(stop, "what if it speeds up for 5 s instead?")
    assert not _changes_motion(stop, "what if it takes 5 s instead?")


def test_a_signed_deceleration_is_braking() -> None:
    signed = "A car moving at 20 m/s has acceleration -2 m/s^2 for 5 s. How far does it travel?"
    assert _changes_motion(signed, "what if it speeds up for 3 s instead?")
    assert not _changes_motion(signed, "what if it decelerates for 3 s instead?")


def test_a_start_from_rest_told_to_start_moving_is_another_motion() -> None:
    rest = "A car starts from rest and reaches 20 m/s in 5 s. How far does it travel?"
    assert _changes_motion(rest, "what if it starts at 10 m/s instead?")
    assert not _changes_motion(rest, "what if it reaches 30 m/s instead?")


def test_a_stop_told_to_end_moving_and_a_varying_acceleration_are_other_motions() -> None:
    stop = "A train moving at 25 m/s comes to a stop in 10 s. How far does it travel?"
    assert _changes_motion(stop, "what if it ends at 5 m/s instead?")
    steady = "A car starts from rest and accelerates at 2 m/s^2 for 5 s. How far does it travel?"
    assert _changes_motion(steady, "and if it takes 10 s with varying acceleration instead?")
    assert not _changes_motion(steady, "and if it takes 10 s instead?")
