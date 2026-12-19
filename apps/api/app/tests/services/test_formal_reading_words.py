"""How a model's setup is held to the question's own words: which numbers it left out, which
quote names which value, and which number is an ordinal (review of #3129, second round)."""

from __future__ import annotations

import json

import pytest

from app.services.formal.left_out import numbers_left_out
from app.services.formal.quotes import held_quote
from app.services.formal.solve import grounded, solve_formal

# A rope at 53° on a 37° slope, the ratios stated for the slope's 37° only: cos 53° is 0.6 too,
# but no ratio the question states is the rope's, so a setup that drops the rope's angle (2.4
# m/s² for about 2.56) left it out.
_ROPE = (
    "A 5 kg box on a rough 37° slope (μ = 0.2) is pulled up the slope by a rope at 53° to the "
    "horizontal with a force of 50 N. Take sin 37° = 0.6, cos 37° = 0.8 and g = 10 m/s^2."
)


@pytest.mark.parametrize(
    ("question", "used", "left"),
    [
        (_ROPE, [5, 0.2, 50, 0.6, 0.8, 10], ("53",)),
        (_ROPE, [5, 0.2, 53, 50, 0.6, 0.8, 10], ()),
        # A ratio stated for its own angle still excuses that angle wherever it is written.
        ("A 37° ramp; sin 37° = 0.6. A block slides 5 m down it.", [0.6, 5], ()),
        # A ratio stated for an angle in symbols may be the angle in degrees the question gives.
        ("A ramp at 37 degrees; take sin θ as 0.60. It slides 5 m.", [0.6, 5], ()),
        # A temperature in words is no angle, in every language the app speaks.
        (
            "Water at 60 degrees centigrade runs down a 60° slope (cos 60° = 0.5) for 3 m.",
            [0.5, 3],
            ("60",),
        ),
        (
            "El agua a 60 grados centígrados baja por una rampa de 60° (cos 60° = 0,5) durante 3 m.",
            [0.5, 3],
            ("60",),
        ),
        (
            "Вода при 60 градусах Цельсия стекает по склону 60° (cos 60° = 0,5) на 3 м.",
            [0.5, 3],
            ("60",),
        ),
        (
            "Water at 60 degrees Kelvin runs down a 60° slope (cos 60° = 0.5) for 3 m.",
            [0.5, 3],
            ("60",),
        ),
    ],
)
def test_only_the_angle_a_ratio_is_stated_for_is_excused(
    question: str, used: list[float], left: tuple[str, ...]
) -> None:
    assert numbers_left_out(question, used) == left


_TWO_CARS = (
    "Two cars, A and B, start together from the same point. Car A moves at 20 m/s and car B "
    "moves at 30 m/s. How far apart are they after 4 s?"
)
_TWO_TRAINS = (
    "Two trains P and Q leave the station together, P at 60 km/h and Q at 40 km/h. "
    "How far apart are they after 2 h?"
)
_DROPPED = "A ball is dropped from 15 m above the ground. How long does it take to land?"


@pytest.mark.parametrize(
    ("quote", "question", "held"),
    [
        # "B" is written in the sentence before, naming both cars: no word of another sentence
        # points the quote at car A's 20.
        ("car B moves at 20 m/s", _TWO_CARS, "car B moves at 20 m/s"),
        ("car A moves at 20 m/s", _TWO_CARS, "car A moves at 20 m/s"),
        # A name in one letter stands right beside its value: Q's is the 40, not P's 60.
        ("Q at 60 km/h", _TWO_TRAINS, "Q at 60 km/h"),
        ("train Q at 40 km/h", _TWO_TRAINS, "Q at 40 km/h"),
        # A run is found on a number's boundaries: "5 m above the ground" is not in "15 m".
        ("ball 5 m above the ground", _DROPPED, "ball 5 m above the ground"),
        ("ball from 15 m above the ground", _DROPPED, "from 15 m above the ground"),
    ],
)
def test_a_quote_is_held_to_its_own_clause_and_numbers(
    quote: str, question: str, held: str
) -> None:
    assert held_quote(quote, question) == held


@pytest.mark.parametrize(
    ("value", "quote", "found"),
    [
        (5.0, "5 m above the ground", False),  # only inside the question's 15 m
        (15.0, "15 m above the ground", True),
        (5.0, "5 m", False),
    ],
)
def test_a_quote_is_in_the_question_only_on_its_number_s_boundaries(
    value: float, quote: str, found: bool
) -> None:
    assert grounded(value, quote, _DROPPED) is found


def _charge_setup(quote: str, unit: str) -> dict[str, object]:
    return {
        "givens": [
            {"symbol": "q", "value": "2", "unit": unit, "quote": quote},
            {"symbol": "V", "value": "100", "unit": "V", "quote": "100 V"},
        ],
        "unknowns": [{"symbol": "E", "unit": "eV"}],
        "equations": ["E = q*V"],
        "asked": [{"symbol": "E", "unit": "eV", "answer": 200}],
    }


_ALPHA = (
    "An alpha particle with charge 2e is accelerated through a potential difference of 100 V. "
    "How much energy does it gain, in eV?"
)


def test_a_charge_in_e_is_an_amount_not_an_ordinal() -> None:
    """ "2e" is two elementary charges when the given is in e: its "e" is the unit, never the
    French ordinal's ending ("la 2e seconde")."""
    result = json.loads(solve_formal(json.dumps(_charge_setup("charge 2e", "e")), _ALPHA))
    assert result["solved"], result["reason"]
    assert result["answers"][0]["value"] == pytest.approx(200)


def test_an_ordinal_ending_that_is_another_unit_is_still_an_ordinal() -> None:
    """ "2e" read in coulombs is no amount of coulombs: still a position, and refused."""
    result = json.loads(solve_formal(json.dumps(_charge_setup("charge 2e", "C")), _ALPHA))
    assert not result["solved"]
