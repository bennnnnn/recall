"""A card's options shuffled unless its words name one by letter (``quiz_hold.shuffled``).

The STEM chat (2026-12-03/04) found the key on the first option on p-a#9, #16, #32, #46, #58,
#65 and #70: 11 of the 42 cards kept the model's order (key first) because a quantity's
symbol in their maths ("$H = 13.2$ m", "$F = BIL$"), a unit ("2.0 A", "J/kg°C)"), a part's
"(a)" or a "+ C" read as an option's letter, or an option said "above". Each card here is
one of them, as the chat showed it.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.modules.chat.quiz_hold import shuffled

_CARDS: list[dict[str, Any]] = [
    # p-a#46: "$F = …$" in the maths.
    {
        "question": (
            "A 1200 kg van travels around a circular bend of radius 60 m at 15 m/s. What "
            "centripetal force acts on it?"
        ),
        "options": ["4,500 N", "300 N", "18,000 N", "900 N"],
        "answer": 0,
        "explanation": (
            "Centripetal-force formula: $F = \\frac{mv^2}{r}$. Substitution: $F = \\frac{1200 "
            "\\times 15^2}{60} = 4,500\\ \\text{N}$. Answer: 4,500 N."
        ),
    },
    # p-b#26: a current in amperes after the maths.
    {
        "question": (
            "A battery has an emf of 9.0 V and an internal resistance of 0.4 Ω. It is "
            "connected to a 4.1 Ω resistor. What is the current in the circuit?"
        ),
        "options": ["2.25 A", "2.0 A", "1.8 A", "2.5 A"],
        "answer": 1,
        "explanation": (
            "$R_{tot} = 4.1 + 0.4 = 4.5\\,\\Omega$, so $I = E/R_{tot} = 9.0/4.5 = 2.0$ A"
        ),
    },
    # p-b#76: "J/kg°C)" in the question.
    {
        "question": (
            "How much heat is needed to raise 2.0 kg of water (c = 4200 J/kg°C) from 25 °C "
            "to 95 °C?"
        ),
        "options": ["210,000 J", "588,000 J", "630,000 J", "840,000 J"],
        "answer": 1,
        "explanation": "Q = mcΔT = 2.0 × 4200 × (95 − 25) = 2.0 × 4200 × 70 = 588,000 J",
    },
    # m-a#60: a question in parts, its options "(a) … (b) …".
    {
        "question": (
            "Let $f(x) = 3x - 2$ and $g(x) = x^2 + 1$. (a) Find $(f \\circ g)(2)$. (b) Find "
            "$(g \\circ f)(x)$."
        ),
        "options": [
            "(a) $13$  (b) $9x^2 - 12x + 5$",
            "(a) $13$  (b) $3x^2 + 1$",
            "(a) $21$  (b) $9x^2 - 12x + 5$",
            "(a) $5$  (b) $9x^2 + 1$",
        ],
        "answer": 0,
        "explanation": (
            "$g(2) = 2^2 + 1 = 5$, so $f(5) = 3(5) - 2 = 13$. For (b), $g(f(x)) = (3x - 2)^2 + "
            "1 = 9x^2 - 12x + 5$, giving (a) $13$, (b) $9x^2 - 12x + 5$."
        ),
    },
    # m-b#37: an area "A = …" in plain words.
    {
        "question": (
            "A triangle has two sides of 7 cm and 10 cm with an included angle of 65°. Find "
            "its area."
        ),
        "options": ["31.7 cm²", "35 cm²", "63.4 cm²", "70 cm²"],
        "answer": 0,
        "explanation": "A = ½ × 7 × 10 × sin 65° = 35 × 0.9063 = 31.7 cm²",
    },
    # m-b#54: the constant of integration.
    {
        "question": "Find $\\int x\\sin x\\,dx$.",
        "options": [
            "$-x\\cos x+\\sin x+C$",
            "$x\\cos x-\\sin x+C$",
            "$-x\\sin x+\\cos x+C$",
            "$x\\sin x+\\cos x+C$",
        ],
        "answer": 0,
        "explanation": "Let $u=x$, so $\\int x\\sin x\\,dx=-x\\cos x+\\sin x+C$.",
    },
    # maya#57 (the 500-turn chat): "above the ground" names no other option.
    {
        "question": (
            "A ball is launched horizontally at 8 m/s from a 20 m high cliff. Which value is "
            "the same for the falling ball at every moment?"
        ),
        "options": [
            "Its horizontal speed",
            "Its vertical speed",
            "Its total speed",
            "Its height above the ground",
        ],
        "answer": 0,
        "explanation": "Nothing acts sideways, so the horizontal speed stays at 8 m/s.",
    },
]


@pytest.mark.parametrize("card", _CARDS)
def test_a_symbol_unit_or_part_is_no_option_letter(card: dict[str, Any]) -> None:
    moved = shuffled(card)
    assert moved is not card
    assert sorted(moved["options"]) == sorted(card["options"])
    assert moved["options"][moved["answer"]] == card["options"][card["answer"]]


@pytest.mark.parametrize(
    "explanation",
    [
        # p-b#48: "so option C" keeps its card's order.
        "$c_m = 498.3$. Recheck: the value is $498$, so option C.",
        "La respuesta es la C, porque 2 + 2 = 4.",
        "(c) is right.",
        "C) holds.",
        # Review of #2781: a letter before a spaced bracket, "option" in lower case, maths.
        "48 / 4 = 12 m/s. B (24 m/s) doubles it.",
        "la respuesta correcta es la A (12 m/s)",
        "La B (24 m/s) duplica el resultado.",
        "Halve it, so option a.",
        "Halve it, so option $A$.",
    ],
)
def test_a_card_naming_an_option_by_letter_keeps_its_order(explanation: str) -> None:
    card = {**_CARDS[1], "explanation": explanation}
    assert shuffled(card) is card


@pytest.mark.parametrize("last", ["All of the above", "All above"])
def test_an_option_naming_the_others_keeps_its_order(last: str) -> None:
    card = {**_CARDS[6], "options": ["Its speed", "Its height", "Its mass", last]}
    assert shuffled(card) is card


def test_a_bracket_touching_a_letter_is_a_symbol() -> None:
    card = {**_CARDS[5], "explanation": "Differentiate: F(x) = -x cos x + sin x + C."}
    assert shuffled(card) is not card
