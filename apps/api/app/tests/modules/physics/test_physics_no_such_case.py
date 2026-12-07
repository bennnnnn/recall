"""A law whose result says its case does not happen: the reply says what happens instead.

STEM round, 2026-12-06 (kofi n26): at the top of a vertical circle at 2 m/s the reply's card
said "T = -2.90 N (toward the centre)" while its own text said a negative tension is
impossible. T = m(v²/r - g) below √(gr) is negative: a string can only pull, so it goes
slack, the tension is 0 and the ball leaves the circle there. The solver declines the
negative value; the prompt now says why, and asks for no worked block and no card.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.modules.physics.out_of_range import result_out_of_range, result_without_a_case
from app.modules.physics.prompt import solve_or_say_why

_SETTINGS = Settings(math_tools_enabled=True)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        # kofi n25's question with n26's speed.
        (
            "A 0.5 kg ball on a string moves in a vertical circle of radius 1 m. At the top its "
            "speed is 2 m/s. Find the tension at the top. g = 9.8",
            "gives T = -2.9 N: a string can only pull, so it goes slack",
        ),
        (
            "A 0.5 kg ball on a string moves in a vertical circle of radius 1 m. At the top its "
            "speed is 2 m/s. what's the tension then?",
            "gives T = -2.905 N: a string can only pull, so it goes slack",
        ),
        (
            "A 1000 kg car goes over a hump of radius 10 m at 15 m/s. Find the normal force at "
            "the top.",
            "a road can only push, so the car leaves the road at the crest",
        ),
    ],
)
def test_a_result_that_says_its_case_does_not_happen_is_the_answer(text: str, said: str) -> None:
    reason = result_without_a_case(text, _SETTINGS)
    assert reason is not None and said in reason
    # Not a sign to check: the values are right, the case is gone.
    assert result_out_of_range(text) is None
    _outcome, block, no_answer = solve_or_say_why(text, _SETTINGS, None)
    assert block is None and no_answer is not None and no_answer.stated
    assert said in no_answer.note
    assert "no answer card" in no_answer.note and "Physics sign check" not in no_answer.note


def test_a_speed_that_keeps_the_string_taut_is_answered() -> None:
    text = (
        "A 0.5 kg ball on a string moves in a vertical circle of radius 1 m. At the top its "
        "speed is 4 m/s. Find the tension at the top. g = 9.8"
    )
    assert result_without_a_case(text, _SETTINGS) is None
    outcome, block, no_answer = solve_or_say_why(text, _SETTINGS, None)
    assert outcome == "verified" and no_answer is None
    assert block is not None and block.display_answer == r"3.10\,\mathrm{N}"


@pytest.mark.parametrize(
    "text",
    [
        # Another body's g: the extract refuses Earth's, and on Pluto the string stays taut
        # (review of #2901).
        "On Pluto, a 0.5 kg ball on a string moves in a vertical circle of radius 1 m. At the "
        "top its speed is 2 m/s. Find the tension at the top.",
        # A rod pushes: at the top it is in compression, never slack (review of #2901).
        "A 2 kg mass on a light rod of length 0.5 m moves in a vertical circle; at the top its "
        "speed is 1 m/s. Find the tension in the rod at the top.",
        # Another ask beside it: the case answers one part, the rest is worked (review of
        # #2901, round 2).
        "A 1000 kg car goes over a hump of radius 10 m at 15 m/s. Find the normal force at the "
        "top and the car's kinetic energy.",
    ],
)
def test_no_slack_string_where_the_string_would_not_go_slack(text: str) -> None:
    assert result_without_a_case(text, _SETTINGS) is None
    _outcome, _block, no_answer = solve_or_say_why(text, _SETTINGS, None)
    assert no_answer is None or "slack" not in no_answer.note


def test_a_name_that_starts_like_rod_is_no_rod() -> None:
    text = (
        "Rodrigo swings a 0.5 kg ball on a string in a vertical circle of radius 1 m. At the "
        "top its speed is 4 m/s. Find the tension at the top."
    )
    outcome, block, no_answer = solve_or_say_why(text, _SETTINGS, None)
    assert outcome == "verified" and no_answer is None
    assert block is not None and block.display_answer == r"3.10\,\mathrm{N}"
