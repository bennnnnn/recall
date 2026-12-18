"""A question that places bodies by positions, not arms, is declined by the moments readers
(``extractors.scale_places``).

Physics round, 2026-12-17: "a uniform metre rule is pivoted at the 30 cm mark and balances
when a 0.5 N weight hangs at the 10 cm mark. weight of the rule?" was checked 0.17 N, the
10 cm and 30 cm read as arms (the rule weighs 0.5 N). Two readers that placed each force on
the scale were wrong in new ways under review (#3118), so the class declines.
"""

from __future__ import annotations

import pytest

from app.modules.physics import extract
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.extractors.scale_places import placed_off_the_pivot
from app.modules.physics.solver import solve_physics


def _answer(text: str) -> tuple[str | None, float] | None:
    extract._extract_physics_intent.cache_clear()
    extract.needs_physics.cache_clear()
    intent = extract_physics_intent(text)
    if intent is None:
        return None
    return intent.physics_op, solve_physics(intent).quantities[0].value


@pytest.mark.parametrize(
    "text",
    [
        # The live turn, and its wordings.
        "a uniform metre rule is pivoted at the 30 cm mark and balances when a 0.5 N weight"
        " hangs at the 10 cm mark. weight of the rule?",
        "A uniform metre rule is pivoted at 30 cm. A 0.5 N weight hangs at 10 cm and it "
        "balances. What is the weight of the rule?",
        "A uniform beam of length 6 m is pivoted at x = 2 m. A 120 N load hangs at x = 0.5 m."
        " What is the weight of the beam?",
        "A uniform meter stick is supported at the 0.3 m point. A 1.5 N load hangs at the "
        "0.1 m point and the stick balances. Find the weight of the meter stick.",
        # Review of #3118, round 2: each was answered wrong by a scale reader.
        "A light metre rule is pivoted at the 50 cm mark. A 3 N weight hangs at the 20 cm "
        "mark. A string tied at the 90 cm mark keeps it horizontal. Find the force on the pivot.",
        "A light rod AB 2 m long is pivoted 0.5 m from end A. A 300 N load hangs 0.1 m from "
        "end A. What force 0.8 m from end B balances it?",
        "A non-uniform metre rule is balanced at the 40 cm mark when a 2 N weight hangs at "
        "the 10 cm mark. What is the weight of the rule?",
        "A 2 N weight is suspended at the 20 cm mark of a light metre rule pivoted at the "
        "50 cm mark. What upward force at the 10 cm mark keeps the rule level?",
        # A reaction at the supports is no torque (declined, as on main).
        "A uniform plank is supported at both ends. A 600 N man stands 1 m from one end. "
        "Find the reaction at each support.",
        # Distances from two ends.
        "A see-saw is pivoted 1 m from the left end. A 300 N child sits 0.2 m from the right "
        "end. What force at the left end balances it?",
    ],
)
def test_positions_are_never_read_as_arms(text: str) -> None:
    assert _answer(text) is None


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # Arms from the pivot, and the readings the gate never touches.
        (
            "A 50 N force acts on a rod pivoted at one end, 3 m from that end. What is the torque?",
            ("torque", 150.0),
        ),
        ("A 30 N force acts 0.5 m from a pivot. What is the moment?", ("torque", 15.0)),
        (
            "A see-saw is balanced: a 400 N child sits 2 m from the pivot. Where must a 500 N "
            "child sit?",
            ("moment_balance", 1.6),
        ),
        # Hooke's law with a position and a support (review of #3118).
        (
            "A spring is suspended from a support. A 2 N weight stretches it by x = 5 cm. Find "
            "the spring constant.",
            ("spring_constant_force", 40.0),
        ),
    ],
)
def test_arms_and_other_readings_still_answer(text: str, answer: tuple[str, float]) -> None:
    found = _answer(text)
    assert found is not None
    assert found[0] == answer[0] and found[1] == pytest.approx(answer[1])


@pytest.mark.parametrize(
    "text",
    [
        "A 2 m lever has its fulcrum 0.4 m from a 500 N load. What effort at the other end "
        "lifts it?",
        "a crowbar 1.2 m long with the pivot 10 cm from the end lifts a 900 N rock.",
        "A uniform rod is pivoted at its centre. A 4 N weight hangs 20 cm from the pivot.",
        "A car travels from A to the station at 20 m/s.",
    ],
)
def test_arms_from_one_place_are_no_positions(text: str) -> None:
    assert not placed_off_the_pivot(text)
