"""Each worked step ends on its own result, and a rule is said once for a run of steps.

"Solve 2x^2 - 7x + 3 = 0" (pre-launch test, 2026-12-01) showed "2x - 1 + 1 = 0 + 1" and never
"2x = 1", "2x/2 = 1/2" and never "x = 1/2", and its last step jumped from "x - 3 + 3 = 0 + 3"
to "x = 1/2 or x = 3". The substitution in an integral repeated its rule on three steps.
"""

from __future__ import annotations

import re

import pytest

from app.core.config import Settings
from app.modules.math.tools import _build_verified_block, extract_math_intent
from app.modules.math.tools import maybe_direct_math_reply as direct


def _block(text: str):
    intent = extract_math_intent(text)
    assert intent is not None, f"no intent for {text!r}"
    return _build_verified_block(intent, Settings(math_tools_enabled=True))


def _steps(reply: str) -> dict[int, list[str]]:
    """Each numbered step's maths lines, by its number."""
    found: dict[int, list[str]] = {}
    for part in reply.split("\n\n"):
        heading = re.match(r"\*\*(\d+)\. ", part)
        if heading is not None:
            found[int(heading.group(1))] = re.findall(r"^\$(.+)\$\s*$", part, re.MULTILINE)
    return found


@pytest.mark.parametrize(
    ("text", "ends"),
    [
        (
            "Solve 2x^2 - 7x + 3 = 0",
            [r"2 x = 1", r"x = \frac{1}{2}", r"x = 3"],
        ),
        ("solve x^2 - 5x + 6 = 0", [r"x = 2", r"x = 3"]),
        ("solve 3x^2 + 5x - 2 = 0", [r"x = -2", r"3 x = 1", r"x = \frac{1}{3}"]),
    ],
)
def test_each_factor_move_ends_on_its_result(text: str, ends: list[str]) -> None:
    block = _block(text)
    reply = direct(block, text)
    assert reply is not None
    # After "Factor" and "Set each factor equal to zero", each move's last line.
    lasts = [lines[-1] for lines in _steps(reply).values()][2:]
    assert lasts == ends, reply
    # The roots together are the card's, not a line of the last factor's move.
    assert r"\text{ or }" not in reply.split("**Answer**")[0]
    # The trace still closes on the card's value.
    assert block.key_steps[-1].formula == block.canonical_answer


def test_a_rule_is_said_once_for_the_steps_in_a_row_that_use_it() -> None:
    text = "Integrate (2x+1) e^(x^2+x) dx"
    reply = direct(_block(text), text)
    assert reply is not None
    assert reply.count("Substitution: $u = g(x)$, so $du = g'(x) \\, dx$") == 1
    # A different rule after it is still said.
    assert "Substitution: write the answer in the original variable" in reply
