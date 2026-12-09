# ruff: noqa: RUF003 -- a comment writes the working's minus and multiplication signs.
"""Practice cards on what is left of a reactant, held to the chemistry solvers' answer.

Live (Lesson 5 Practice, 2026-12-07): a card asked how much H₂ is left over from 42.0 g of N₂
and 9.0 g of H₂ in N₂ + 3H₂ → 2NH₃ and keyed 2.82 g with working that contradicted itself. It
also stated "and produce 20.0 g of NH₃", which may say the reaction stopped short, so the server
reads none of it and gives no verdict: the card is held to its own working. Asked without the
product's amount, H₂ is the limiting reagent, none of it is left, and a card none of whose
options is 0 g goes.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.chat.quiz_check import server_verdicts
from app.modules.chat.quiz_hold import held_cards
from app.modules.chat.quiz_values import Verdict, verdict

_LIVE_CARD: dict[str, Any] = json.loads(
    """{"label": "Lesson 5 Practice", "question": "For N₂ + 3H₂ → 2NH₃, you start with 42.0 g of N₂ and 9.0 g of H₂ and produce 20.0 g of NH₃. How much H₂ is left over?", "options": ["1.71 g", "2.82 g", "6.18 g", "4.80 g"], "answer": 1, "explanation": "n(N₂) = 42.0/28.02 = 1.499 mol → 2.998 mol NH₃. n(H₂) = 9.0/2.016 = 4.464 mol → 2.976 mol NH₃, so H₂ limits (theoretical yield = 50.7 g, percent yield = 39.4%). H₂ is fully used — but the question's answer key treats N₂ as limiting instead: 1.499 × 3 = 4.497 mol H₂ used = 9.07 g, which exceeds the 9.0 g given, so check the ratio carefully. The listed correct option, 2.82 g, comes from N₂ being limited by 9.0 − 6.18."}"""
)

# The excess reactant asked, keyed to what is left of it: (1.499 − 1.488) mol × 28.014 g/mol,
# 0.3 g to the givens' one place. "0 g" beside it is no rounding of 0.3 g.
_EXCESS_CARD: dict[str, Any] = {
    "label": "Lesson 5 Practice",
    "question": (
        "For N₂ + 3H₂ → 2NH₃, you start with 42.0 g of N₂ and 9.0 g of H₂. "
        "How much N₂ is left over?"
    ),
    "options": ["2.82 g", "0.31 g", "0 g", "1.50 g"],
    "answer": 1,
    "explanation": (
        "n(N₂) = 42.0 / 28.014 = 1.499 mol and n(H₂) = 9.0 / 2.016 = 4.464 mol, which is 1.488 "
        "reaction units against N₂'s 1.499, so H₂ limits. N₂ used = 1.488 mol, so "
        "(1.499 − 1.488) mol × 28.014 g/mol = 0.31 g of N₂ is left."
    ),
}


# Review of #2953: the limiting reagent asked, keyed to the excess reactant's 0.31 g.
_LIMITING_KEYED_TO_EXCESS: dict[str, Any] = {
    "label": "Lesson 5 Practice",
    "question": (
        "For N₂ + 3H₂ → 2NH₃, you start with 42.0 g of N₂ and 9.0 g of H₂. "
        "How much H₂ is left over?"
    ),
    "options": ["0.31 g", "0.62 g", "2.82 g", "6.18 g"],
    "answer": 0,
    "explanation": "N₂ is in excess by 0.31 g, so 0.31 g is left.",
}


def _settings() -> Any:
    from app.core.config import get_settings

    return get_settings().model_copy(update={"quiz_check_wait_seconds": 30.0})


def _reply(card: dict[str, Any]) -> str:
    fence = f"```quiz\n{json.dumps(card, ensure_ascii=False)}\n```"
    return f"Try this one.\n\n### Your turn\n\n{fence}\n"


async def test_the_live_card_with_its_product_amount_gets_no_server_verdict() -> None:
    assert await server_verdicts([_LIVE_CARD], _settings(), confirm_keys=True) == [None]


async def test_the_live_card_asked_cleanly_none_of_whose_options_is_left_goes() -> None:
    card = {
        **_LIVE_CARD,
        "question": _LIVE_CARD["question"].replace(" and produce 20.0 g of NH₃", ""),
    }
    verdicts = await server_verdicts([card], _settings(), confirm_keys=True)
    assert verdicts == [Verdict(None)]
    assert "```quiz" not in held_cards(_reply(card), verdicts)


async def test_a_card_keyed_to_the_excess_left_stands() -> None:
    verdicts = await server_verdicts([_EXCESS_CARD], _settings(), confirm_keys=True)
    assert verdicts == [Verdict(1)]
    held = held_cards(_reply(_EXCESS_CARD), verdicts)
    [card] = [json.loads(part.split("\n```")[0]) for part in held.split("```quiz\n")[1:]]
    # The options may be shuffled; the key stays on the right one.
    assert card["options"][card["answer"]] == "0.31 g"


async def test_a_card_keyed_to_the_other_reactants_leftover_goes() -> None:
    verdicts = await server_verdicts([_LIMITING_KEYED_TO_EXCESS], _settings(), confirm_keys=True)
    assert verdicts == [Verdict(None)]
    assert "```quiz" not in held_cards(_reply(_LIMITING_KEYED_TO_EXCESS), verdicts)


@pytest.mark.parametrize(
    ("canonical", "options", "right"),
    [
        # A bare zero is none at all: no measured value rounds to it (review of #2953).
        ("Limiting reagent = H2; m(H2 left) = 0 g", ["0.31 g", "0.62 g", "2.82 g", "6.18 g"], None),
        ("Limiting reagent = H2; m(N2 left) = 0.3 g", ["0 g", "0.3 g", "2.8 g"], 1),
        # A zero to places is a rounding like any decimal.
        ("m(O2 left) = 0.00 g", ["0.002 g", "0.5 g", "1.2 g"], 0),
    ],
)
def test_a_zero_holds_only_zero(canonical: str, options: list[str], right: int | None) -> None:
    assert verdict(canonical, options) == Verdict(right)


# Review of #2953, round 2: whole-number givens.
_MOLES_TO_GRAMS: dict[str, Any] = {
    "label": "Practice",
    "question": (
        "2H2 + O2 -> 2H2O. 2 mol H2 and 3 mol O2 react. How many grams of O2 are left over?"
    ),
    "options": ["32 g", "64 g", "96 g", "16 g"],
    "answer": 1,
    "explanation": "H2 limits: 2 mol uses 1 mol O2, so 2 mol O2 = 64 g is left.",
}
_WHOLE_GRAMS: dict[str, Any] = {
    "label": "Practice",
    "question": "N2 + 3H2 -> 2NH3. 28 g of N2 and 6 g of H2 react. How much N2 is left over?",
    "options": ["0.21 g", "0.42 g", "1.2 g", "2.1 g"],
    "answer": 0,
    "explanation": "H2 limits: 0.9921 mol of N2 reacts of 0.9995 mol, so 0.21 g is left.",
}


async def test_a_card_on_whole_number_givens_is_held_or_left_to_its_working() -> None:
    verdicts = await server_verdicts([_MOLES_TO_GRAMS, _WHOLE_GRAMS], _settings())
    # 64 g, the data's usual figures; 0.21 g the givens cannot tell from none: no verdict,
    # never a "0 g" that drops the right card.
    assert verdicts == [Verdict(1), None]
