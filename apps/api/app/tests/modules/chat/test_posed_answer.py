"""An answer to the question the last reply set is graded against the server's solve of it.

Live turns from the 500-turn chat of 2026-12-03: "A/(x+1) + B/(x-2). 3x+5 = A(x-2) +
B(x+1). x = -1: 2 = -3A so A = 2/3. ... answer: (2/3)ln|x+1| + (11/3)ln|x-2| + C" was
told "Your answer is correct" (aisha#140); "(5,3)", a wrong pick on a card of vectors, was
read as a point, solved, and stamped as a verified card on the next lesson's example (leo#34).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.posed_answer import note_the_posed_key, posed_maths, problem_of
from app.modules.chat.turn_prep.augment import picks_a_card_option

# aisha#139, the reply before the answer.
_QUESTION_2 = (
    "Your answer is correct: $\\int x e^{x}\\,dx = xe^{x} - e^{x} + C$, with $u = x$ and "
    "$dv = e^{x}\\,dx$.\n\nHere's a harder one.\n\n**Question 2:** Evaluate the integral "
    "$\\int \\frac{3x + 5}{(x+1)(x-2)}\\,dx$ using partial fraction decomposition. Show how "
    "you find the constants, then give the final answer including the constant of integration."
)
_ANSWER_2 = (
    "A/(x+1) + B/(x-2). 3x+5 = A(x-2) + B(x+1). x = -1: 2 = -3A so A = 2/3. x = 2: 11 = 3B so "
    "B = 11/3. answer: (2/3)ln|x+1| + (11/3)ln|x-2| + C"
)
# leo#33, the lesson reply whose card "(5,3)" answered.
_VECTORS = (
    "### Your turn\n\n```quiz\n"
    '{"label": "Exercise 2", "question": "Vector A is (6, 2) and vector B is (1, 5). What is '
    'A − B?", "options": ["(5, −3)", "(7, 7)", "(5, 3)", "(−5, 3)"], "answer": 0, '
    '"explanation": "Subtract component by component: 6 - 1 = 5 and 2 - 5 = -3."}\n```\n'
)


def _read(follow: str, subject: str = "maths") -> TurnDecision:
    return TurnDecision.model_validate({"live": False, "subject": subject, "follow": follow})


def _row(role: str, content: str) -> Any:
    return SimpleNamespace(role=role, content=content, id=None)


def _ctx(reply: str, message: str) -> Any:
    return SimpleNamespace(
        instant_reply=None,
        verified_subject=None,
        money=None,
        regenerate_backup=None,
        recent_messages=[_row("user", "harder pls"), _row("assistant", reply)],
        prompt_messages=[
            {"role": "system", "content": "rules"},
            {"role": "user", "content": message},
        ],
    )


def _settings() -> Any:
    from app.core.config import get_settings

    return get_settings()


def test_the_posed_question_is_the_last_paragraphs_maths() -> None:
    assert posed_maths(_QUESTION_2) == "\\int \\frac{3x + 5}{(x+1)(x-2)}\\,dx"
    assert problem_of("x^2 = 4") == "Solve $x^2 = 4$"
    assert posed_maths(_VECTORS) is None  # a card is graded by its own key
    assert posed_maths("Want to try a similar problem?") is None


async def test_an_answer_to_a_posed_integral_is_graded_against_the_servers_solve() -> None:
    ctx = _ctx(_QUESTION_2, _ANSWER_2)
    await note_the_posed_key(ctx, _settings(), _read("answer"))
    [note] = [m["content"] for m in ctx.prompt_messages if "Worked out by the app" in m["content"]]
    assert "- \\frac{2 \\ln\\left|x + 1\\right|}{3}" in note
    assert ctx.prompt_messages[-1]["content"] == _ANSWER_2


async def test_working_read_as_a_solve_gets_the_key_too() -> None:
    # aisha#143: "x = 3sin t, dx = 3cos t dt, ... so -sqrt(9-x^2)/x + arcsin(x/3) + C", read
    # as "solve", passed with the wrong sign on arcsin.
    reply = (
        "**Question 4:** Use the trigonometric substitution $x = 3\\sin\\theta$ to evaluate "
        "$\\int \\frac{\\sqrt{9 - x^{2}}}{x^{2}}\\,dx$. Give your final answer in terms of $x$."
    )
    ctx = _ctx(reply, "so -sqrt(9-x^2)/x + arcsin(x/3) + C")
    await note_the_posed_key(ctx, _settings(), _read("solve"))
    [note] = [m["content"] for m in ctx.prompt_messages if "Worked out by the app" in m["content"]]
    assert "- \\arcsin" in note


async def test_no_key_for_a_message_that_answers_nothing_posed() -> None:
    for read in (
        _read("explain"),
        _read("answer", "everyday"),
    ):
        ctx = _ctx(_QUESTION_2, "why partial fractions?")
        await note_the_posed_key(ctx, _settings(), read)
        assert len(ctx.prompt_messages) == 2


def _request(reply: str, message: str) -> Any:
    return SimpleNamespace(
        content=message,
        recent_messages=[_row("user", "8.7"), _row("assistant", reply)],
        omit_message_ids=None,
    )


def test_a_message_that_is_a_card_option_is_no_problem_to_solve() -> None:
    assert picks_a_card_option(_request(_VECTORS, "(5,3)"))
    assert picks_a_card_option(_request(_VECTORS, "(7, 7)"))
    assert not picks_a_card_option(_request(_VECTORS, "what is (6,2) minus (1,5)?"))
    assert not picks_a_card_option(_request(_QUESTION_2, "(5,3)"))
