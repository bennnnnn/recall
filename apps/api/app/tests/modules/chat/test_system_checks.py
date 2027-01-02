"""One joint solution, followed by a check of each original equation."""

import pytest

from app.modules.math.solve.linear_system_steps import elimination_trace
from app.services.text.md_fence_scan import iter_closed_fences
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import route_case, saved_reply


@pytest.mark.parametrize(
    ("question", "move", "answer", "rows"),
    [
        (
            "Solve x+y=10 and x-y=2 by elimination and check.",
            "Add the equations",
            "x = 6, y = 4",
            2,
        ),
        (
            "Solve 2x+3y=12 and 4x-3y=6 by substitution. Check the solution.",
            "Substitute into equation",
            "x = 3, y = 2",
            2,
        ),
        (
            "Solve and check 2x+y=5 and x-2y=1.",
            "Substitute into equation",
            r"x = \frac{11}{5}, y = \frac{3}{5}",
            2,
        ),
        ("Solve the system x+y=5 and 2x+2y=12. Check your answer.", "0 = 2", "no solution", 1),
        (
            "Solve x+y=5 and 2x+2y=10. Check the solution.",
            "free variable",
            "infinitely many solutions",
            2,
        ),
        ("Solve x+y+z=6, x-y=0, y-z=0. Check the solution.", "equation", "x = 2, y = 2, z = 2", 3),
        (
            "Solve x+y+z=6, x-y=0, y-z=0. Check the solution by substitution.",
            "equation",
            "x = 2, y = 2, z = 2",
            3,
        ),
    ],
)
async def test_checked_system_lesson(question: str, move: str, answer: str, rows: int) -> None:
    route = await route_case(Case("systems", "math", question, Expect(), ""))
    assert route.instant_text
    saved = await saved_reply(route)
    for reply in (route.instant_text, saved):
        [(start, end, card)] = iter_closed_fences(reply, "answer")
        assert answer in card
        assert move in reply[:start]
        if reply == saved:
            assert "verified: true" in card
        after = reply[end:].strip().partition("\n\n")[0]
        assert reply.count("**Check**") == 1
        assert after.startswith("**Check**")
        assert len(after.splitlines()) == rows + 1
        assert all(
            line.startswith("$") and line.rstrip().endswith("$") for line in after.splitlines()[1:]
        )
        if rows == 1:
            assert r"0 \ne 2" in after
        else:
            assert after.count(" = ") == rows


def test_elimination_skips_a_zero_pivot_and_checks_all_original_rows() -> None:
    rows = [("y+z", "5"), ("x+y", "3"), ("x-z", "-2"), ("x+y+z", "6")]
    trace = elimination_trace(rows, ["x", "y", "z"], "finite")
    assert trace
    assert len(trace[2].splitlines()) == 4
    assert r"\left(2\right) + \left(3\right) = 5" in trace[2]
    assert not elimination_trace(rows, ["x", "y", "z"], "infinite")
    assert not elimination_trace([("x*y", "6"), ("x+y", "5")], ["x", "y"], "finite")


async def test_every_row_of_an_elimination_is_shown_reduced() -> None:
    """Rows 2 and 3 both come to y + 2z = 8; "(2) from (3)" is 0 = 0 only once row 3 is."""
    question = "Solve x+y+z=6, x+2y+3z=14, 2x+3y+4z=20 and check."
    route = await route_case(Case("systems", "math", question, Expect(), ""))
    assert route.instant_text
    reply = route.instant_text
    rows = [line for line in reply.splitlines() if "equation (3)**" in line]
    assert len(rows) == 2 and reply.index(rows[0]) < reply.index(rows[1])
    assert reply.count("y + 2 z = 8") == 2
