"""A practice card never asks the problem whose answer is on the screen (``practice_worked``).

p-a#84 (STEM chat, 2026-12-03/04): after "yes" to "Want to try a similar problem?", the reply
worked a 2.0 kg mass on a 50 N/m spring to T = 1.26 s, then set that very problem as the card.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.chat.lesson import lesson_calls
from app.modules.chat.practice_asked import hold_new_practice
from app.modules.chat.practice_worked import worked_already
from app.modules.chat.quiz_cards import PracticeCard, practice_cards

_SPRING = {
    "label": "Exercise 3",
    "question": "A 2.0 kg mass oscillates on a spring with k = 50 N/m. Find the period.",
    "options": ["0.157 s", "0.628 s", "1.257 s", "0.314 s"],
    "answer": 2,
    "explanation": "$T = 2\\pi\\sqrt{\\frac{2.0}{50}} = 2\\pi(0.2) \\approx 1.26\\,\\mathrm{s}$",
}
_WORKED = (
    "**Given**  \n$m = 2.0\\,\\mathrm{kg}$  \n$k = 50\\,\\mathrm{N/m}$\n\n**Required**  \n"
    "$T$ (period) and $f$ (frequency)\n\n**Solution**\n\n$T = 2 \\pi \\sqrt{\\frac{2.0}{50}}$  \n"
    "$T = 1.2566\\,\\mathrm{s} \\approx 1.26\\,\\mathrm{s}$\n\n$f = 0.7958\\,\\mathrm{Hz}$\n\n"
    "**Answer**\n\n```answer\nverified: false\nT = 1.26\\,\\mathrm{s}, f = 0.80\\,\\mathrm{Hz}\n```"
)
_P_A_84 = f"{_WORKED}\n\n```quiz\n{json.dumps(_SPRING)}\n```"
# p-a#83, the problem before: a floating cube, its answer 0.12 m.
_CUBE = (
    "**Given**  \n$L = 0.20\\,\\mathrm{m}$  \n$\\rho = 600\\,\\mathrm{kg/m³}$\n\n**Required**  \n"
    "$h$\n\n**Answer**\n\n```answer\nverified: false\n0.12\\,\\mathrm{m}\n```\n\n"
    "Want to try a similar problem?"
)


def _card(body: dict[str, Any]) -> PracticeCard:
    [card] = practice_cards(f"```quiz\n{json.dumps(body)}\n```")
    return card


def test_p_a_84_card_is_the_problem_just_worked() -> None:
    assert worked_already(_card(_SPRING), _P_A_84, [_CUBE, "A wooden cube…"])


def test_a_new_problem_after_a_worked_one_is_new() -> None:
    other = {**_SPRING, "question": "A 0.5 kg mass on a spring with k = 200 N/m. Its period?"}
    other["options"] = ["0.314 s", "0.628 s", "1.257 s", "0.157 s"]
    other["answer"] = 0
    assert not worked_already(
        _card(other), f"Here's one.\n\n```quiz\n{json.dumps(other)}\n```", [_CUBE]
    )


def test_the_same_small_numbers_on_another_problem_are_another_problem() -> None:
    # maya#5: log base 3 after log base 2 worked to 4; the card's givens are 3, 1, 3 and 2.
    worked = "**Given**\n$\\log_2 x + \\log_2 (x - 2) = 3$\n\n**Answer**\n\n```answer\nverified: true\nx = 4\n```"
    card = {
        "question": "Solve log base 3 of (x + 1) + log base 3 of (x - 3) = 2",
        "options": ["x = 4", "x = 2", "x = -2", "x = 3"],
        "answer": 0,
    }
    text = f"Your turn.\n\n```quiz\n{json.dumps(card)}\n```"
    assert not worked_already(_card(card), text, [worked, "check my hw"])


def _state(text: str) -> Any:
    return SimpleNamespace(
        settings=Settings(_env_file=None),  # type: ignore[call-arg]
        text=text,
        usage={},
        on_status=None,
        server_text=False,
        was_cancelled=False,
        ctx=SimpleNamespace(
            prompt_messages=[{"role": "system", "content": "rules"}],
            user_message_content="yes",
            recent_messages=[
                SimpleNamespace(role="user", content="A wooden cube 0.20 m on each side…"),
                SimpleNamespace(role="assistant", content=_CUBE),
            ],
            regenerate_backup=None,
        ),
    )


@pytest.mark.asyncio
async def test_p_a_84_gets_a_fresh_card(monkeypatch: pytest.MonkeyPatch) -> None:
    fresh = {
        "question": "A 0.5 kg mass oscillates on a spring with k = 200 N/m. Find the period.",
        "options": ["0.314 s", "0.628 s", "1.257 s", "0.157 s"],
        "answer": 0,
        "explanation": "$T = 2\\pi\\sqrt{0.5/200} = 2\\pi(0.05) = 0.314$ s",
    }

    async def fake(**kwargs: Any) -> Any:
        return kwargs["schema"].model_validate(fresh)

    monkeypatch.setattr(lesson_calls, "complete_structured", fake)
    [card] = practice_cards(await hold_new_practice(_state(_P_A_84)))
    assert card.question == fresh["question"]


@pytest.mark.asyncio
async def test_p_a_84_with_no_fresh_card_loses_the_repeat(monkeypatch: pytest.MonkeyPatch) -> None:
    async def none(**_kwargs: Any) -> Any:
        return None

    monkeypatch.setattr(lesson_calls, "complete_structured", none)
    held = await hold_new_practice(_state(_P_A_84))
    assert practice_cards(held) == [] and held.startswith("**Given**")


def test_a_units_power_and_a_sign_are_no_givens() -> None:
    # Review of #2787: "a = 4\\,\\mathrm{m/s^2}" counted its 2, and "-4" was no 4.
    worked = (
        "**Given**\n$u = -4\\,\\mathrm{m/s}$\n$a = 3\\,\\mathrm{m/s^2}$\n$t = 5\\,\\mathrm{s}$\n\n"
        "**Required**\n$v$\n\n**Answer**\n\n```answer\nverified: true\n11\\,\\mathrm{m/s}\n```"
    )
    card = {
        "question": "A cart moving at −4 m/s accelerates at 3 m/s² for 5 s. Its final velocity?",
        "options": ["11 m/s", "19 m/s", "-19 m/s", "15 m/s"],
        "answer": 0,
    }
    text = f"{worked}\n\n```quiz\n{json.dumps(card)}\n```"
    assert worked_already(_card(card), text, [])
