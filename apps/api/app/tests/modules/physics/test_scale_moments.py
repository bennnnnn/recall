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


# Review of #3118: a scale reading only when every force is owned by the one place in its
# clause, each place by at most one force, one unknown, and places from one origin.
@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # The force after its place in a clause of its own: W = 3 * 30 / 40.
        (
            "A uniform metre rule is pivoted at the 50 cm mark. At the 20 cm mark hangs a 3 N "
            "weight, and at the 90 cm mark hangs an unknown weight W. Find W.",
            2.25,
        ),
        (
            "A light metre rule is pivoted at the 40 cm mark. At the 10 cm mark hangs a 4 N "
            "weight; what force at the 70 cm mark balances it?",
            4.0,
        ),
        # Places from the same end.
        (
            "A light rod is pivoted 30 cm from the left end. A 2 N weight hangs 10 cm from the "
            "left end. What force 60 cm from the left end balances it?",
            4.0 / 3.0,
        ),
        # A load in kN.
        (
            "A light beam is pivoted at the 2 m mark. A 0.5 kN load hangs at the 1 m mark. What"
            " force at the 4 m mark balances it?",
            250.0,
        ),
    ],
)
def test_a_scale_read_beyond_doubt_is_solved(text: str, answer: float) -> None:
    assert _answer(text) == pytest.approx(answer)


@pytest.mark.parametrize(
    "text",
    [
        # Two unknowns: the rule's weight and another weight.
        "A uniform metre rule is pivoted at the 30 cm mark. A 0.5 N weight hangs at the 10 cm "
        "mark. An unknown weight hangs at the 90 cm mark. What is the weight of the rule?",
        "A uniform metre rule is pivoted at the 30 cm mark. A 0.5 N weight hangs at the 10 cm "
        "mark. A second, unknown weight hangs at the 90 cm mark. Find the weight of the rule.",
        # A load as heavy as the rule: three turning moments.
        "A uniform metre rule weighing 2 N is pivoted at the 40 cm mark. A 2 N weight hangs at "
        "the 70 cm mark. What force at the 10 cm mark balances it?",
        "A uniform metre rule weighing 2 N is pivoted at the 30 cm mark. A 2 N weight hangs at "
        "the 90 cm mark. What force at the 10 cm mark balances it?",
        # "Carrying (or with) a weight of" is a load; the rule's own weight is not stated.
        "A uniform metre rule carrying a weight of 0.5 N at the 90 cm mark is pivoted at the 40"
        " cm mark. What force at the 10 cm mark keeps it level?",
        "A uniform metre rule with a weight of 0.5 N at the 90 cm mark is pivoted at the 40 cm "
        "mark. What force at the 10 cm mark keeps it level?",
        # A load in kN beside one in N: three moments with the beam's weight asked.
        "A uniform 4 m beam is pivoted at the 2.5 m mark. A 100 N load hangs at the 3.5 m mark."
        " A 0.1 kN load hangs at the 4 m mark. Find the weight of the beam.",
        # Distances from two ends.
        "A light metre rule is pivoted 30 cm from the left end. A 2 N weight hangs 40 cm from "
        "the right end. What force at 10 cm from the left end balances it?",
        # Neither light nor uniform, off its middle: its weight acts where nothing says.
        "A metre rule is pivoted at the 40 cm mark. A 2 N weight hangs at the 10 cm mark. What "
        "force at the 90 cm mark balances it?",
        # Two forces in one clause, and a force in a clause with no place.
        "A light metre rule is pivoted at the 50 cm mark. A 2 N and a 3 N weight hang at the 20"
        " cm mark. What force at the 90 cm mark balances it?",
        "A light metre rule is pivoted at the 50 cm mark. A 2 N weight hangs from it. What "
        "force at the 90 cm mark balances it?",
        # The rule's weight in a unit no force is written in.
        "A uniform metre rule weighing 0.2 kg is pivoted at the 30 cm mark. A 1 N weight hangs "
        "at the 10 cm mark. What force at the 90 cm mark balances it?",
    ],
)
def test_a_scale_not_placed_beyond_doubt_is_declined(text: str) -> None:
    assert extract_physics_intent(text) is None


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # A distance "from that end" with the pivot at that end is an arm, as main read it.
        (
            "A uniform beam is pivoted at one end. A 50 N force acts 3 m from that end. What is"
            " the torque about the pivot?",
            150.0,
        ),
        (
            "A rod is pivoted at one end. A 10 N force is applied 0.3 m from that end. Find the"
            " torque.",
            3.0,
        ),
    ],
)
def test_a_distance_from_the_pivots_end_is_still_an_arm(text: str, answer: float) -> None:
    assert _answer(text) == pytest.approx(answer)


def test_unread_holds_every_reading_of_a_scale_to_the_scales_own() -> None:
    from app.modules.physics.schemas import PhysicsIntent
    from app.modules.physics.unread import unread_in_reading

    def moment(f1: float, d1: float, d2: float) -> PhysicsIntent:
        return PhysicsIntent(
            kind="torque",
            physics_op="moment_balance",
            physics_params={"F1": f1, "d1": d1, "d2": d2},
            physics_units={"F1": "N", "d1": "cm", "d2": "cm"},
            operation="solve",
        )

    live = (
        "a uniform metre rule is pivoted at the 30 cm mark and balances when a 0.5 N weight "
        "hangs at the 10 cm mark. weight of the rule?"
    )
    # Marks read as arms (the live 0.17 N) are unread; the scale's own reading stands.
    assert unread_in_reading(moment(0.5, 10.0, 30.0), live) == "positions on a scale"
    assert unread_in_reading(moment(0.5, 20.0, 20.0), live) is None
    # Marks the scale's reader declines are read by no other reader.
    three = (
        "A uniform metre rule weighing 2 N is pivoted at the 40 cm mark. A 2 N weight hangs at"
        " the 70 cm mark. What force at the 10 cm mark balances it?"
    )
    assert unread_in_reading(moment(2.0, 30.0, 30.0), three) == "positions on a scale"
    # A distance from the pivot's own end marks no scale.
    end = (
        "A uniform beam is pivoted at one end. A 50 N force acts 3 m from that end. What is the"
        " torque about the pivot?"
    )
    torque = PhysicsIntent(
        kind="torque",
        physics_op="torque",
        physics_params={"F": 50.0, "d": 3.0},
        physics_units={"F": "N", "d": "m"},
        operation="solve",
    )
    assert unread_in_reading(torque, end) is None
