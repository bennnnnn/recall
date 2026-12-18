"""Places written on a scale are positions; each arm is a position less the pivot's
(``extractors.scale_moments``).

Physics round, 2026-12-17: "a uniform metre rule is pivoted at the 30 cm mark and balances
when a 0.5 N weight hangs at the 10 cm mark. weight of the rule?" was checked 0.17 N, the
10 cm and 30 cm read as arms; the arms are 20 cm each (the rule weighs at its 50 cm mark),
so the rule weighs 0.5 N.
"""

from __future__ import annotations

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.solver import solve_physics


def _answer(text: str) -> float | None:
    intent = extract_physics_intent(text)
    if intent is None:
        return None
    return solve_physics(intent).quantities[0].value


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # The live turn.
        (
            "a uniform metre rule is pivoted at the 30 cm mark and balances when a 0.5 N weight"
            " hangs at the 10 cm mark. weight of the rule?",
            0.5,
        ),
        (
            "A uniform metre rule is pivoted at 30 cm. A 0.5 N weight hangs at 10 cm and it "
            "balances. What is the weight of the rule?",
            0.5,
        ),
        (
            "A uniform metre rule is pivoted at x = 30 cm. A 0.5 N weight hangs at x = 10 cm. It"
            " balances. Find the weight of the rule.",
            0.5,
        ),
        (
            "A uniform metre rule balances on a knife-edge at the 40 cm mark when a 2 N weight "
            "hangs at the 10 cm mark. What is the weight of the rule?",
            6.0,
        ),
        (
            "A uniform meter stick is supported at the 0.3 m point. A 1.5 N load hangs at the "
            "0.1 m point and the stick balances. Find the weight of the meter stick.",
            1.5,
        ),
        (
            "A uniform metre rule of weight 1 N is pivoted at the 40 cm mark. What force at the "
            "10 cm mark keeps it balanced?",
            1.0 / 3.0,
        ),
        (
            "A metre rule is pivoted at its 50 cm mark. A 2 N weight hangs at the 20 cm mark. "
            "What weight at the 90 cm mark balances it?",
            1.5,
        ),
        (
            "A uniform metre rule is pivoted at the 50 cm mark. A 3 N weight hangs at the 20 cm"
            " mark. What force at the 80 cm mark balances it?",
            3.0,
        ),
        (
            "A uniform 4 m plank is pivoted at the 1.5 m mark; a 200 N child sits at the 0.5 m "
            "mark and it balances. Find the weight of the plank.",
            400.0,
        ),
        (
            "A uniform beam of length 6 m is pivoted at x = 2 m. A 120 N load hangs at x = 0.5 m."
            " What is the weight of the beam?",
            180.0,
        ),
        (
            "A uniform rod 2 m long is pivoted 0.5 m from one end. A 30 N weight hangs at 0 m "
            "from that end. What is the weight of the rod?",
            30.0,
        ),
        (
            "The uniform metre rule is balanced at the 60 cm mark by a 0.8 N weight at the 90 cm"
            " mark. Calculate the weight of the metre rule.",
            2.4,
        ),
    ],
)
def test_places_on_a_scale_are_positions(text: str, answer: float) -> None:
    assert _answer(text) == pytest.approx(answer)


@pytest.mark.parametrize(
    "text",
    [
        # Its weight is asked but nothing places its middle: not uniform, or no length.
        "A metre rule is pivoted at the 30 cm mark and balances when a 0.5 N weight hangs at "
        "the 10 cm mark. weight of the rule?",
        "A uniform plank is pivoted at its 1 m point and a 200 N child sits at the 0.2 m point."
        " What is the weight of the plank?",
        # A place asked for, a mass for a weight, an unknown turning moment: none read.
        "A uniform metre rule is pivoted at the 30 cm mark. Where must a 2 N weight be hung to "
        "balance it if the rule weighs 1 N?",
        "A uniform metre rule pivoted at the 30 cm mark balances with a 50 g mass at the 10 cm "
        "mark. Mass of the rule?",
        # A uniform rule off its middle whose weight nobody states turns it too.
        "A uniform metre rule is pivoted at the 40 cm mark. A 2 N weight hangs at the 10 cm "
        "mark. What force at the 90 cm mark balances it?",
    ],
)
def test_a_scale_nothing_places_is_declined(text: str) -> None:
    assert extract_physics_intent(text) is None


def test_arms_from_the_pivot_are_still_arms() -> None:
    assert _answer(
        "A see-saw is balanced at its centre. A 300 N child sits 2 m from the pivot. Where must"
        " a 400 N child sit?"
    ) == pytest.approx(1.5)
    assert _answer("A force of 50 N acts 2 m from a pivot. What is the moment?") == 100.0
