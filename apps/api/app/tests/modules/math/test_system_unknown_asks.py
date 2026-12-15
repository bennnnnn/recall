"""A system's own unknowns asked one by one are one solve: "Find x, then find y".

"2x + y = 7 and x - y = 2. Find x, then find y." read "then find" as a second operation the
system's reading did not carry, so nothing solved it, and the model's own working went wrong
(y = -1) or carded "y = 1, x = 3 and y = 1" (2026-12-14). Asking for the equations' own
unknowns asks the same solve; another operation still declines.
"""

from __future__ import annotations

import pytest

from app.modules.math.tools.extract import extract_math_intent


@pytest.mark.parametrize(
    ("text", "variables"),
    [
        ("2x + y = 7 and x - y = 2. Find x, then find y.", ["x", "y"]),
        ("Solve the system 2x + y = 7 and x − y = 2. Find x, then find y.", ["x", "y"]),
        ("Find x, then find y: x + y = 10, x − y = 4.", ["x", "y"]),
        ("x + y = 10 and x - y = 4. Find x and then solve for y.", ["x", "y"]),
    ],
)
def test_a_system_asked_unknown_by_unknown_is_read(text: str, variables: list[str]) -> None:
    intent = extract_math_intent(text)

    assert intent is not None and intent.kind == "system"
    assert sorted(intent.system_variables or []) == variables


@pytest.mark.parametrize(
    "text",
    [
        # Another operation, or a letter no equation holds.
        "Solve 2x + 1 = 7 and then find x squared.",
        "Solve 2x+1=7, then graph y = 2x + 1.",
        "2x + y = 7 and x - y = 2. Find x, then find z.",
        # The unknowns, then something more of them (review of #3070).
        "2x + y = 7 and x - y = 2. Find x, then find y and x + y.",
        "Solve 2x + 1 = 7, then find x and the value of 2x - 1.",
    ],
)
def test_another_operation_still_declines(text: str) -> None:
    assert extract_math_intent(text) is None
