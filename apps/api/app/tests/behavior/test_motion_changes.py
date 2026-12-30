"""The model may quote the new time correctly while dropping a change in motion."""

import pytest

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
        posed_changes=(("5 seconds", "10 s"),) if read_change else None,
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
