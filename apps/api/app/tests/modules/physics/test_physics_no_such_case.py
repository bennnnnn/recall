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
        # A force too weak to move the body (QA chat, 2026-12-09): the reply had the box "slide
        # down the ramp at 1.60 m/s²" though the push beat gravity along the slope.
        # Which case the values give, worked out (review of #2980): 10 N holds it at rest.
        (
            "physics hw: a 2 kg box is pushed up a 30 degree ramp with a 10 N force, "
            "coefficient of friction 0.2. whats the acceleration",
            "F is at least mg sin θ \u2212 μmg cos θ = 6.41 N, so a body at rest stays at rest: a = 0",
        ),
        # 5 N does not: it slides down at (9.81 - 3.40 - 5)/2 = 0.71 m/s².
        (
            "physics hw: a 2 kg box is pushed up a 30 degree ramp with a 5 N force, "
            "coefficient of friction 0.2. whats the acceleration",
            "slides down the slope at a = (mg sin θ \u2212 μmg cos θ \u2212 F)/m = 0.71 m/s²",
        ),
        (
            "A 10 kg box is pushed with a 15 N horizontal force across a floor, coefficient of "
            "friction 0.3. Find its acceleration.",
            "the applied force is weaker than friction, μmg",
        ),
        (
            "A 20 kg crate is pulled by a rope at 30 degrees above the horizontal with a 40 N "
            "force, coefficient of friction 0.4. Find the acceleration.",
            "F cos θ, is weaker than friction",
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


@pytest.mark.parametrize(
    "text",
    [
        "A 2 kg box is pushed up a 30 degree ramp with a 20 N force. The coefficient of "
        "friction is 0.2. Find the acceleration.",
        "a 2 kg box, coefficient of friction 0.2, im pushing it up the ramp with 20 N, the ramp "
        "is at 30 degrees. whats the acceleration",
        # The object between the verb and "up", a hyphen, an adjective (review of #2980).
        "A student pushes a 2 kg box up a 30 degree ramp with a 20 N force, mu 0.2. Find the "
        "acceleration.",
        "A 2 kg box is pushed up a 30-degree ramp with a 20 N force, mu 0.2. Find the "
        "acceleration.",
        "A 2 kg box is pushed up a rough 30 degree incline with a 20 N force, mu 0.2. Find the "
        "acceleration.",
    ],
)
def test_a_push_up_a_ramp_acts_along_it(text: str) -> None:
    """ "Pushed up a 30 degree ramp" names no "parallel to the ramp": the push is along it,
    as textbooks write it. 20 N - 9.81 N - 3.40 N over 2 kg is 3.40 m/s² up the slope."""
    outcome, block, no_answer = solve_or_say_why(text, _SETTINGS, None)
    assert outcome == "verified" and no_answer is None
    assert block is not None and block.display_answer == r"3.40\,\mathrm{m/s²}"


@pytest.mark.parametrize(
    "text",
    [
        # A horizontal push up a slope presses into it too: F cos θ along it, not F (review).
        "A 5 kg box is pushed up a 25 degree incline by a horizontal 60 N force, mu 0.1. Find "
        "the acceleration.",
        "A 5 kg box is pushed up a 25 degree incline with a horizontal push of 60 N, mu 0.1. "
        "Find the acceleration.",
        "A 5 kg block is pushed up a 25 degree incline by a 60 N force that is horizontal, mu "
        "0.1. Find the acceleration.",
        "A 5 kg block is pushed up a 25 degree incline by a 60 N force parallel to the "
        "horizontal, mu 0.1. Find the acceleration.",
        # After the push stops the body only slows (review), in any tense or words.
        "A 2 kg box is pushed up a 30 degree incline with 40 N, mu 0.2, then the push stops. "
        "Find the acceleration after the push stops.",
        "A 2 kg box is pushed up a 30 degree ramp with a 40 N force, mu 0.2. Once the pushing "
        "stopped, what is its acceleration?",
        "A 2 kg box is pushed up a 30 degree ramp with a 40 N force, mu 0.2, then the push ends. "
        "Find the acceleration.",
        "A 2 kg box is pushed up a 30 degree ramp with a 40 N force, mu 0.2. When the force is "
        "let go, what is the acceleration?",
        # A wall is no slope: "pushed up" alone names none (review).
        "A 2 kg block is pushed up a vertical wall by a 40 N force at 30 degrees to the "
        "vertical, coefficient of friction 0.2. Find the acceleration.",
    ],
)
def test_no_push_along_the_slope_where_the_question_says_otherwise(text: str) -> None:
    outcome, block, _no_answer = solve_or_say_why(text, _SETTINGS, None)
    assert outcome != "verified" and block is None


def test_a_case_said_of_a_variant_quotes_the_variants_own_equation() -> None:
    """Pushed down at an angle, the floor presses back with mg + F sin θ (review)."""
    text = (
        "A 20 kg crate is pushed with 40 N at 30 degrees below the horizontal, coefficient of "
        "friction 0.3. Find the acceleration."
    )
    reason = result_without_a_case(text, _SETTINGS)
    assert reason is not None and r"\mu(mg + F\sin\theta)" in reason


def test_a_rope_pulled_up_on_a_level_floor_is_still_the_angled_pull() -> None:
    text = (
        "A 20 kg box on a level floor is pulled up by a rope at 30 degrees above the horizontal "
        "with 100 N, coefficient of friction 0.3. Find the acceleration."
    )
    outcome, block, _no_answer = solve_or_say_why(text, _SETTINGS, None)
    assert outcome == "verified" and block is not None
    assert block.display_answer == r"2.14\,\mathrm{m/s²}"
