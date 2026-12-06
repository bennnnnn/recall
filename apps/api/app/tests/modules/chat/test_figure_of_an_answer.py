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
    follow: str,
    subject: str = "maths",
    picture: str = "none",
    answers: bool | None = None,
    **given: bool,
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
        return _figure_wanted(task, **given)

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


@pytest.mark.parametrize("follow", ["explain", "more"])
def test_a_maths_line_about_the_last_reply_gets_no_teaching_figure(follow: str) -> None:
    """lena#12 (STEM round, 2026-12-06): "wait so is x ≥ 12 right or not?", after a reply that
    marked x ≥ 12 wrong for 3x + 7 ≥ 19, got a number line of x ≥ 12."""
    assert _wanted(follow) is None


@pytest.mark.parametrize("follow", ["explain", "more"])
def test_a_physics_line_about_the_last_reply_keeps_its_problem_s_picture(follow: str) -> None:
    """Physics draws the chat's problem, not the line's values (review of #2791's regenerate
    case: "why does a ball thrown straight up slow down?" keeps its picture)."""
    assert _wanted(follow, "physics") == ("physics", "teach")


@pytest.mark.parametrize(("follow", "after"), [("answer", "asked_back"), ("pick", "after_card")])
def test_an_answer_to_a_posed_question_gets_no_teaching_figure(follow: str, after: str) -> None:
    """An answer to the question the reply set as text, no card ("x = 5" after "solve
    5x - 3 = 2x + 9"), draws the student's answer no more than a card's answer does; a pick
    only of a card's options."""
    flags: dict[str, bool] = {after: True}
    assert _wanted(follow, "maths", "none", None, **flags) is None
    # Its problem read back in (``followup_problem``), or one it poses itself, is drawn.
    assert _wanted(follow, "maths", "none", None, reworked=True, **flags) == ("math", "teach")
    assert _wanted(follow, "maths", "none", None, own=True, **flags) == ("math", "teach")


def test_a_pick_of_a_listed_problem_is_taught() -> None:
    """Review of #2896: a pick after a question that set no card picks a problem."""
    assert _wanted("pick", asked_back=True) == ("math", "teach")


def test_a_picture_asked_of_the_last_reply_still_comes() -> None:
    assert _wanted("explain", picture="graph") == ("math", "asked")
