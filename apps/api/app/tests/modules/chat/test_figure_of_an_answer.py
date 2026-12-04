"""A student's answer to a practice card is theirs to check, never the turn's picture
(stem-math-a#18, 2026-12-03).

After a practice card "Solve -4x + 3 > 19", the student answered "x > -4". The reply marked
it wrong (x < -4) and the teaching figure drew a number line of "x > -4", the wrong answer,
under it.
"""

from __future__ import annotations

import asyncio

import pytest

from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.figure_turn import _figure_wanted


def _wanted(
    follow: str, subject: str = "maths", picture: str = "none", answers: bool | None = None
) -> object:
    async def read() -> TurnDecision:
        return TurnDecision.model_validate(
            {
                "live": False,
                "subject": subject,
                "follow": follow,
                "picture": picture,
                "answers": answers,
            }
        )

    async def run() -> object:
        task = asyncio.ensure_future(read())
        await task
        return _figure_wanted(task)

    return asyncio.run(run())


@pytest.mark.parametrize(("subject", "picture"), [("maths", "none"), ("physics", "graph")])
def test_an_answer_to_a_practice_card_gets_no_figure(subject: str, picture: str) -> None:
    assert _wanted("answer", subject, picture, answers=True) is None


def test_a_value_the_reply_asked_for_keeps_its_figure() -> None:
    """ "A block slides down a 30° slope", the reply asks for the mass, then "5 kg": the read
    calls it an answer, and the problem's setup is still drawn (review of #2803)."""
    assert _wanted("answer", "physics", "none") == ("physics", "teach")


def test_a_new_question_still_gets_its_teaching_figure() -> None:
    assert _wanted("none") == ("math", "teach")
