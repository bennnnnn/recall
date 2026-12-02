"""A direct maths reply that is only its card goes to the model for its working, unless the
message is a calculator's sum (maths QA round, 2026-12-02: "Factor completely: 2x^3 - 8x",
a three-unknown system and "what if it was 35%?" got the checked card alone)."""

from __future__ import annotations

import pytest

from app.modules.math.match.calculator import calculator_sum
from app.modules.math.tools.direct import maybe_direct_math_reply
from app.services.solving import VerifiedMathBlock

_CARD_ONLY = VerifiedMathBlock(text="verified", canonical_answer="4")


@pytest.mark.parametrize("text", ["2+2", "what is 12 * 15", "sqrt(144)", "2^10"])
def test_a_calculator_sum_keeps_its_instant_card(text: str) -> None:
    assert calculator_sum(text)
    assert maybe_direct_math_reply(_CARD_ONLY, text) == "```answer\n4\n```\n"


@pytest.mark.parametrize(
    "text",
    [
        "Factor completely: 2x^3 - 8x",
        "Solve the system: x + y + z = 6, 2x - y + z = 3, x + 2y - z = 2.",
        "and what if it was 35%?",
        "simplify 18/24",
    ],
)
def test_a_question_that_is_no_sum_leaves_a_card_alone_to_the_model(text: str) -> None:
    assert not calculator_sum(text)
    assert maybe_direct_math_reply(_CARD_ONLY, text) is None
