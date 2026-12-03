"""A line about the last reply is no new problem: the server's solve of its own words never
stands over the reply (500-turn chat test, 2026-12-03; ``decision.instant_by_read``).

A Thévenin lesson went wrong, and the student's complaints were solved as problems: "where did
3.33 A come from?? … the answer is 3 ohm" as V = IR (a checked 9.99 V card and a circuit of
3.33 A through 3 Ω under the reply's right 7.2 V and 2.4 Ω), and "wouldnt V_th just be 10 V?"
as I = V / R ("The verified answer is 3.33 A"). In another chat "x = 1..5, y = 62 71 68 80 85",
asked worked step by step, got a checked "x = 0.5, y = 2.04e9" under a right trend line.
The turn's read called each line an ask about the last reply (``follow`` explain).
"""

from __future__ import annotations

import pytest

from app.modules.chat.decision.turn_decision import TurnDecision
from app.tests.behavior.finalize_probe import answer_cards, finalize_reply

_CIRCUIT = (
    "my hw: a 12 V battery, R1 = 4 ohm in series, then R2 = 6 ohm and R3 = 3 ohm in parallel. "
    "teach me thevenin"
)
_LESSON = (
    "Take your circuit: a 12 V battery, R1 = 4 Ω in series, then R2 = 6 Ω and R3 = 3 Ω in "
    "parallel. With R3 as the load, V_Th is the voltage across R2 with R3 removed."
)
_COMPLAINT = (
    "ok this is making it worse honestly. where did 3.33 A come from?? and your quiz says the "
    "answer is 3 ohm but the explanation says 1.2. can you just redo the thevenin of my "
    "original hw circuit across R3, slowly and correctly"
)
_REDONE = (
    "The 3.33 A came from nowhere: it belongs to a different circuit. Here is yours.\n\n"
    "**Given**  \n$V = 12\\ \\text{V}$  \n$R_1 = 4\\ \\Omega$  \n$R_2 = 6\\ \\Omega$  \n"
    "$R_3 = 3\\ \\Omega$\n\n**Required**  \n$V_{Th}$ and $R_{Th}$ across $R_3$\n\n"
    "**Solution**\n\n**Ohm's law**  \n$I = \\frac{12}{4 + 6}$  \n$I = 1.2\\ \\text{A}$  \n"
    "$V_{Th} = 1.2 \\times 6$  \n$V_{Th} = 7.2\\ \\text{V}$\n\n"
    "**Parallel resistance formula**  \n$R_{Th} = \\frac{4 \\times 6}{4 + 6}$  \n"
    "$R_{Th} = 2.4\\ \\Omega$\n\n**Answer**\n\n```answer\n"
    "V_{Th} = 7.2\\,\\mathrm{V},\\ R_{Th} = 2.4\\,\\Omega\n```"
)
_DOUBT = (
    "um im confused, that whole example contradicted itself twice. also for the quiz if the 3 "
    "ohm is removed theres no current so wouldnt V_th just be 10 V?"
)
_EXPLAINED = (
    "You're partly right. Take a 10 V source, $2\\,\\Omega$ in series, then $3\\,\\Omega$ as the "
    "load. With the load removed no current flows, so $V_{Th} = 10\\,\\text{V}$, and with the "
    "source shorted $R_{Th} = 2\\,\\Omega$. Reattached: $I = \\frac{10}{2+3} = 2\\,\\text{A}$."
)
_TREND = "Can you add a trend line? quiz 1 62, quiz 2 71, quiz 3 68, quiz 4 80, quiz 5 85"
_TREND_REPLY = "The linear trend line is **y = 5.8x + 59.2**, where $x$ is the quiz number."
_DATA = "can you actually compute it step by step? x = 1..5, y = 62 71 68 80 85"
_FITTED = (
    "**Solution**\n\n$\\bar{x} = 3$  \n$\\bar{y} = 73.2$  \n$m = \\frac{55}{10}$  \n$m = 5.5$  \n"
    "$b = 73.2 - (5.5)(3)$  \n$b = 56.7$\n\n**Answer**\n\n```answer\ny = 5.5x + 56.7\n```"
)
_EXPLAIN = TurnDecision(live=False, think=False, subject="physics", follow="explain")

CASES = [
    pytest.param(
        _COMPLAINT, _REDONE, ((_CIRCUIT, _LESSON),), ("9.99", "```simulation"), "7.2", id="aisha-33"
    ),
    pytest.param(_DOUBT, _EXPLAINED, ((_CIRCUIT, _LESSON),), ("3.33",), "", id="aisha-32"),
    pytest.param(
        _DATA, _FITTED, ((_TREND, _TREND_REPLY),), ("0.5", "10^{9}"), "5.5x", id="aisha-108"
    ),
]


def _history(turns: tuple[tuple[str, str], ...]) -> tuple[tuple[str, str], ...]:
    return tuple(pair for asked, said in turns for pair in (("user", asked), ("assistant", said)))


@pytest.mark.parametrize(("line", "reply", "turns", "wrong", "card"), CASES)
@pytest.mark.asyncio
async def test_the_solve_of_a_line_about_the_last_reply_goes(
    line: str, reply: str, turns: tuple[tuple[str, str], ...], wrong: tuple[str, ...], card: str
) -> None:
    subject = "maths" if "trend" in turns[0][0] else "physics"
    read = _EXPLAIN.model_copy(update={"subject": subject})
    route, saved = await finalize_reply(line, reply, history=_history(turns), read=read)
    assert route.context.verified_subject is None
    assert not any(value in saved for value in wrong)
    assert "verified: true" not in saved
    assert [card in body for body in answer_cards(saved)] == ([True] if card else [])


@pytest.mark.parametrize(("line", "reply", "turns", "wrong", "card"), CASES[:2])
@pytest.mark.asyncio
async def test_without_the_read_the_line_is_still_solved(
    line: str, reply: str, turns: tuple[tuple[str, str], ...], wrong: tuple[str, ...], card: str
) -> None:
    """What the read now stops: each line, read alone, is solved as a problem of its own.
    (aisha#108's data list is no longer solved alone either: the maths reader reads a list
    of numbers as no product, a fix of its own.)"""
    route, _saved = await finalize_reply(line, reply, history=_history(turns))
    assert route.context.verified_subject is not None
