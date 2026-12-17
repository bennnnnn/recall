"""A dilution operation sets up its concentration question in the chat turn."""

import pytest

from app.modules.chat.turn_prep.intents import plan_turn
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import route_case, saved_reply

_SETUP = "Add 0.1 L of water to 25 mL of 2.00 M HCl."


@pytest.mark.parametrize("ask", ["Find the final concentration.", "What is the new concentration?"])
async def test_a_dilution_instruction_reaches_the_checked_answer(
    ask: str, thread_sympy_executor: None
) -> None:
    route = await route_case(Case("dilution-turn", "chemistry", f"{_SETUP} {ask}", Expect(), ""))
    assert route.solved and route.subject == "chemistry", route.summary()
    reply = await saved_reply(route)
    card = reply.partition("```answer\n")[2].partition("```")[0]
    assert card.strip().splitlines() == ["verified: true", r"c_{2} = 0.40\,\mathrm{mol/L}"]


def test_an_independent_request_after_a_dilution_stays_separate() -> None:
    assert plan_turn(f"{_SETUP} Find the mass of the moon.").multi
