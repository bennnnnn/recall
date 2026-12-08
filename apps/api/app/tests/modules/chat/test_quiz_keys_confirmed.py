# ruff: noqa: RUF003 -- the cards are the live cards, their signs as the models wrote them.
"""A practice card's key shown only when the server or its own right working confirms it.

Every card here is a live card from the STEM chat of 2026-12-03/04 (``chat500``, personas
stem-phys-a, stem-phys-b, stem-math-a), with the turn that showed it. The wrong ones marked
learners who had worked them out right wrong: "i got 3.28 s, 13.16 m and 62.7 m for the range.
none of the options match my range?" (p-a#10), "for the exercise i get 5.18 m/s², 9.81 x
0.5279. thats not one of the options" (p-a#33).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.chat.quiz_arithmetic import held_arithmetic, working_misses
from app.modules.chat.quiz_hold import LEFT_OUT, held_cards, judged
from app.modules.chat.quiz_values import Verdict, verdict
from app.modules.chat.quiz_working import (
    checkable,
    named_options,
    unlettered,
    worked_to,
    writes_option,
    wrong_working,
)

# p-a#9: the range is 62.74 m.
_PROJECTILE: dict[str, Any] = {
    "label": "Exercise 2",
    "question": (
        "A ball is kicked at 25 m/s at 40° above the horizontal on level ground. Find the time "
        "of flight, the maximum height and the range. Use $g = 9.81\\ \\text{m/s}^2$ and "
        "$\\sin 40° = 0.6428$, $\\cos 40° = 0.7660$."
    ),
    "options": [
        "$3.28\\ \\text{s}$, $13.2\\ \\text{m}$, $61.3\\ \\text{m}$",
        "$3.28\\ \\text{s}$, $6.6\\ \\text{m}$, $30.7\\ \\text{m}$",
        "$2.62\\ \\text{s}$, $13.2\\ \\text{m}$, $49.0\\ \\text{m}$",
        "$3.28\\ \\text{s}$, $26.4\\ \\text{m}$, $122.5\\ \\text{m}$",
    ],
    "answer": 0,
    "explanation": (
        "$v_y = 25 \\times 0.6428 = 16.07$ m/s, so $t = 2 \\times 16.07 \\div 9.81 = 3.28$ s. "
        "Height $H = 16.07^2 \\div (2 \\times 9.81) = 13.2$ m. Range $R = 25^2 \\times \\sin "
        "80° \\div 9.81 = 61.3$ m, giving $3.28$ s, $13.2$ m, $61.3$ m."
    ),
}
# p-a#32: 9.81 × 0.5279 is 5.18.
_SLOPE: dict[str, Any] = {
    "label": "Exercise 1",
    "question": "A block slides down a 40° slope with μk = 0.15. Find its acceleration.",
    "options": ["5.35 m/s²", "4.78 m/s²", "5.89 m/s²", "6.02 m/s²"],
    "answer": 0,
    "explanation": (
        "$a = g(\\sin\\theta - \\mu_k\\cos\\theta) = 9.81(\\sin(40^\\circ) - "
        "0.15\\cos(40^\\circ)) = 9.81(0.6428 - 0.1149) = 5.35\\,\\mathrm{m/s²}$"
    ),
}
# p-a#58: √392 is 19.80.
_DROP: dict[str, Any] = {
    "label": "Exercise 2",
    "question": (
        "A 0.50 kg ball is dropped from a height of 20 m. Ignoring air resistance, how fast is "
        "it moving just before it hits the ground?"
    ),
    "options": [
        "$19.6\\,\\mathrm{m/s}$",
        "$392\\,\\mathrm{m/s}$",
        "$9.8\\,\\mathrm{m/s}$",
        "$28\\,\\mathrm{m/s}$",
    ],
    "answer": 0,
    "explanation": (
        "$mgh = \\frac{1}{2}mv^2$, so $v = \\sqrt{2gh} = \\sqrt{2 \\times 9.8 \\times 20} = "
        "\\sqrt{392} \\approx 19.6\\,\\mathrm{m/s}$"
    ),
}
# p-a#77: keyed 0.628 s, its own working 0.314 s.
_SPRING: dict[str, Any] = {
    "label": "Exercise 1",
    "question": "A 0.2 kg mass oscillates on a spring with k = 80 N/m. Find the period.",
    "options": ["1.257 s", "0.314 s", "0.628 s", "0.157 s"],
    "answer": 2,
    "explanation": (
        "$T = 2\\pi\\sqrt{\\frac{m}{k}} = 2\\pi\\sqrt{\\frac{0.2}{80}} = 2\\pi\\sqrt{0.0025} = "
        "2\\pi(0.05) = 0.314\\,\\mathrm{s}$"
    ),
}
# p-a#91: ½ × 2 × 5² is 25.
_SKATER: dict[str, Any] = {
    "label": "Exercise 1",
    "question": (
        "A skateboarder starts from rest and accelerates at 2 m/s² for 5 s. How far does she "
        "travel?"
    ),
    "options": ["25 m", "10 m", "50 m", "100 m"],
    "answer": 2,
    "explanation": "s = ut + ½at² = 0 + ½(2)(5²) = 50 m",
}
# m-a#41: P(2) is 3.
_REMAINDER: dict[str, Any] = {
    "label": "Exercise 1",
    "question": "Find the remainder when $x^3 - 4x^2 + 2x + 7$ is divided by $x - 2$.",
    "options": ["$7$", "$3$", "$15$", "$11$"],
    "answer": 0,
    "explanation": (
        "By the remainder theorem, evaluate $P(2) = 2^3 - 4(2^2) + 2(2) + 7 = 7$. The "
        "remainder is $7$."
    ),
}
# p-b#48: its working reaches 498.3, no option, and names C under a card keyed A.
_ALUMINIUM: dict[str, Any] = {
    "label": "Exercise 1",
    "question": (
        "A 150 g piece of aluminium at 90 °C is dropped into 250 g of water at 15 °C. The final "
        "temperature is 20 °C. Using $c_w = 4186\\,\\mathrm{J/(kg°C)}$, find the specific heat "
        "of the aluminium."
    ),
    "options": [
        "A) $918\\,\\mathrm{J/(kg°C)}$",
        "B) $1046\\,\\mathrm{J/(kg°C)}$",
        "C) $450\\,\\mathrm{J/(kg°C)}$",
        "D) $2093\\,\\mathrm{J/(kg°C)}$",
    ],
    "answer": 0,
    "explanation": (
        "$m_m c_m (T_m - T_f) = m_w c_w (T_f - T_w)$, so $c_m = \\frac{0.25 \\times 4186 \\times "
        "5}{0.15 \\times 70} = \\frac{5232.5}{10.5} = 498.3$. Recheck: the value is "
        "$498\\,\\mathrm{J/(kg°C)}$, so option C."
    ),
}


@pytest.mark.parametrize("card", [_PROJECTILE, _SLOPE, _DROP, _REMAINDER, _ALUMINIUM])
def test_a_key_its_own_wrong_working_reaches_goes(card: dict[str, Any]) -> None:
    assert judged(unlettered(card), None) is None


@pytest.mark.parametrize(
    ("card", "server"),
    [(_SKATER, 0), (_REMAINDER, 1)],
)
def test_a_key_the_server_answers_otherwise_goes_on_wrong_working(
    card: dict[str, Any], server: int
) -> None:
    # Before: the working wrote its own key, so the card stood as "two readings".
    assert judged(card, Verdict(server)) is None


def test_a_key_its_own_working_contradicts_moves_to_the_server_option() -> None:
    # "0.2" in √(0.2/80) is no rounding of the 0.157 option: the working writes 0.314 alone.
    assert judged(_SPRING, Verdict(1)) == {**_SPRING, "answer": 1}


def test_a_drop_speed_near_the_server_value_is_no_longer_held_as_it() -> None:
    # 19.6 m/s against the server's 19.81: 1% off, more than a constant's or a rounding's.
    assert verdict("19.81 m/s", _DROP["options"]) == Verdict(None)


def test_plain_working_is_read_as_maths() -> None:
    assert checkable("s = ut + ½at² = 0 + ½(2)(5²) = 50 m") == (
        "$s = ut + \\frac{1}{2}at^2 = 0 + \\frac{1}{2}(2)(5^2) = 50$ m"
    )
    assert wrong_working(_SKATER)


def test_options_a_model_lettered_lose_their_letters() -> None:
    options = unlettered(_ALUMINIUM)["options"]
    assert options[0] == "$918\\,\\mathrm{J/(kg°C)}$"
    assert unlettered(_SLOPE) is _SLOPE  # no letters, nothing to take off
    words = {**_SLOPE, "options": ["A) yes", "C) no"]}
    assert unlettered(words) is words  # letters out of place: their own words


# Right cards from the same chats, each kept with no server word: their working, every step
# right, writes the key.
_RIGHT: list[dict[str, Any]] = [
    # p-a#25
    {
        "question": (
            "A 12 kg crate sits on a level floor with $\\mu_s = 0.4$ and $\\mu_k = 0.25$. Once "
            "it is already sliding, a horizontal force of 80 N is applied. What is its "
            "acceleration? Use $g = 9.8\\,\\mathrm{m/s^2}$."
        ),
        "options": ["2.75 m/s²", "4.22 m/s²", "6.67 m/s²", "5.55 m/s²"],
        "answer": 1,
        "explanation": (
            "$f_k = \\mu_k m g = 0.25 \\times 12 \\times 9.8 = 29.4$ N. Then $ma = 80 - 29.4 = "
            "50.6$ N, so $a = 50.6 \\div 12 = 4.22$ m/s²."
        ),
    },
    # p-b#75: thousands written with a comma.
    {
        "question": (
            "A 0.8 kg copper block (c = 385 J/kg°C) is cooled from 90 °C to 40 °C. How much "
            "heat energy does it give out?"
        ),
        "options": ["15,400 J", "30,800 J", "154,000 J", "308,000 J"],
        "answer": 0,
        "explanation": "Q = mcΔT = 0.8 × 385 × (90 − 40) = 0.8 × 385 × 50 = 15,400 J",
    },
    # m-a#67: an option of two values.
    {
        "question": (
            "An arithmetic sequence begins 5, 12, 19, … (a) Find the 30th term. (b) Find the "
            "sum of the first 30 terms."
        ),
        "options": [
            "a₃₀ = 208, S₃₀ = 3195",
            "a₃₀ = 208, S₃₀ = 6390",
            "a₃₀ = 215, S₃₀ = 3300",
            "a₃₀ = 201, S₃₀ = 3090",
        ],
        "answer": 0,
        "explanation": (
            "d = 7, so a₃₀ = 5 + 29 × 7 = 208, and S₃₀ = (30/2)(5 + 208) = 15 × 213 = 3195."
        ),
    },
    # m-a#30
    {
        "question": "Solve $x^2 - 7x + 12 = 0$. What is the larger root?",
        "options": ["-3", "3", "-4", "4"],
        "answer": 3,
        "explanation": "Factor $(x-3)(x-4)=0$. Roots are 3 and 4. The larger root is 4.",
    },
    # aisha#94 (the 500-turn chat): distractors explained after the working.
    {
        "question": (
            "A fire truck's siren emits 500 Hz while driving toward a stationary listener at "
            "20 m/s. The speed of sound is 340 m/s. What frequency does the listener hear as "
            "it approaches?"
        ),
        "options": ["470.6 Hz", "531.25 Hz", "500.0 Hz", "521.3 Hz"],
        "answer": 1,
        "explanation": (
            "f' = f·v/(v − vs) = 500 × 340/(340 − 20) = 500 × 340/320 = 531.25 Hz. (470.6 Hz "
            "comes from putting v − vs in the numerator; 521.3 Hz uses the receding "
            "denominator 340 + 20.)"
        ),
    },
    # maya#95: rounded to the nearest whole person.
    {
        "question": (
            "A town's population grows according to P(t) = 5000(1.05)^t. What will the "
            "population be after 4 years? (Round to the nearest whole person)"
        ),
        "options": ["6,078", "5,250", "7,813", "6,250"],
        "answer": 0,
        "explanation": "Substitute t=4: P(4) = 5000 * (1.05)^4 = 5000 * 1.2155 ≈ 6,077.5",
    },
]


@pytest.mark.parametrize("card", _RIGHT)
def test_a_right_card_its_working_works_out_stands(card: dict[str, Any]) -> None:
    assert judged(card, None) == card


def test_a_value_card_with_no_working_to_its_key_goes() -> None:
    card = {**_RIGHT[0], "explanation": "Use Newton's second law with the kinetic friction."}
    assert judged(card, None) is None


# Review of #2780.


@pytest.mark.parametrize(
    "options",
    [
        ["3/4", "2/3", "9/12", "4/3"],
        ["$\\frac{\\sqrt{3}}{2}$", "$\\frac{1}{2}$", "$\\sqrt{3}$", "$1$"],
        ["$2\\pi$", "$\\pi$", "$4\\pi$", "$\\frac{\\pi}{2}$"],
    ],
)
def test_exact_options_are_read_without_a_crash(options: list[str]) -> None:
    card = {
        "question": "Simplify 18/24.",
        "options": options,
        "answer": 0,
        "explanation": "Divide both by 6: 18 ÷ 6 = 3 and 24 ÷ 6 = 4.",
    }
    judged(card, None)  # no ValueError from rounding an exact option
    assert held_cards(f"```quiz\n{json.dumps(card)}\n```", [None])


@pytest.mark.parametrize(
    ("question", "options", "explanation"),
    [
        (
            "A rectangle is 6 cm by 4 cm. What is its perimeter?",
            ["20 cm", "24 cm", "10 cm", "48 cm"],
            "Add the four sides: 6 + 4 + 6 + 4 gives 20 cm.",
        ),
        (
            "What is one fifth of $50?",
            ["$10", "$5", "$25", "$250"],
            "One fifth of $50 is $10.",
        ),
    ],
)
def test_prose_working_with_no_equation_stands_on_its_value(
    question: str, options: list[str], explanation: str
) -> None:
    card = {"question": question, "options": options, "answer": 0, "explanation": explanation}
    assert judged(card, None) == card


def test_a_distractor_named_by_letter_is_no_pick() -> None:
    card = {
        "question": "Which of these is a vector quantity?",
        "options": ["Velocity", "Speed", "Mass", "Time"],
        "answer": 0,
        "explanation": "Velocity has a direction. Option B is incorrect: speed has no direction.",
    }
    assert judged(card, None) == card
    picked = {**card, "explanation": "Speed has a size only, so option B."}
    assert judged(picked, None) is None


def test_a_restated_key_does_not_beat_the_server() -> None:
    # 0.2 kg on 80 N/m: T = 2π√(0.2/80) = 0.314 s. "2π × 0.1" works from a 0.1 nothing gave.
    card = {**_SPRING, "answer": 2, "explanation": "Period T = 2π × 0.1 = 0.628 s"}
    assert judged(card, Verdict(1)) is None
    worked = {**card, "explanation": "T = 2π × 0.05 = 0.314 s, and twice that is 0.628 s."}
    assert judged(worked, Verdict(1)) is None  # its arithmetic reaches 0.314, not its key


@pytest.mark.parametrize(
    ("options", "answer", "explanation"),
    [
        # p-a#84: the period of 2.0 kg on 50 N/m, worked to 1.26 against an option of 1.257.
        (
            ["0.157 s", "0.628 s", "1.257 s", "0.314 s"],
            2,
            "$T = 2\\pi\\sqrt{\\frac{2.0}{50}} = 2\\pi\\sqrt{0.04} = 2\\pi(0.2) "
            "\\approx 1.26\\,\\mathrm{s}$",
        ),
        (
            ["150.80 cm³", "452.39 cm³", "113.10 cm³", "226.19 cm³"],
            0,
            "V = ⅓πr²h = ⅓π × 16 × 9 = 48π ≈ 151 cm³",
        ),
    ],
)
def test_a_last_value_coarser_than_its_option_names_it(
    options: list[str], answer: int, explanation: str
) -> None:
    card = {
        "question": "Find it from 2.0 kg, 50 N/m, radius 4 cm and height 9 cm.",
        "options": options,
        "answer": answer,
        "explanation": explanation,
    }
    assert judged(card, None) == card


def test_a_card_asking_no_sum_needs_none() -> None:
    card = {
        "question": "In which year did the Second World War end?",
        "options": ["1945", "1939", "1918", "1950"],
        "answer": 0,
        "explanation": "Japan surrendered in September 1945.",
    }
    assert judged(card, None) == card


def test_a_reply_whose_wrong_card_goes_says_so() -> None:
    text = f"Here's one to try.\n\n### Your turn\n```quiz\n{json.dumps(_SLOPE)}\n```\n"
    held = held_cards(text, [None])
    assert "```quiz" not in held
    assert held.rstrip().endswith(LEFT_OUT["en"])


def test_arithmetic_from_the_givens_to_its_key_stands_against_the_server() -> None:
    # Two readings: the server's value is never stamped over working it contradicts.
    card = {
        "question": "A sound wave has a frequency of 425 Hz and a wavelength of 0.80 m. Its speed?",
        "options": ["425 m/s", "340 m/s", "272 m/s", "531 m/s"],
        "answer": 1,
        "explanation": "$v = f\\lambda = 425 \\times 0.80 = 340$ m/s",
    }
    assert judged(card, Verdict(0)) == card


@pytest.mark.parametrize(
    ("options", "explanation"),
    [
        (["3/4", "2/3", "9/12", "4/3"], "Divide both by 6: $\\frac{18}{24} = \\frac{3}{4}$."),
        (["$2\\pi$", "$\\pi$", "$4\\pi$", "$3\\pi$"], "$C = 2\\pi r = 2\\pi(1) = 2\\pi$"),
    ],
)
def test_an_exact_key_its_working_ends_on_stands(options: list[str], explanation: str) -> None:
    card = {"question": "Work it out from 18, 24 and r = 1.", "options": options, "answer": 0}
    card["explanation"] = explanation
    assert judged(card, None) == card


def test_a_units_power_is_no_value() -> None:
    card = {
        "question": "A cone has radius 4 cm and height 9 cm. Its volume?",
        "options": ["150.80 cm³", "452.39 cm³", "113.10 cm³", "226.19 cm³"],
        "answer": 0,
        "explanation": "$V = \\frac{1}{3}\\pi (4^2)(9) = 48\\pi \\approx 151\\,\\text{cm}^3$",
    }
    assert judged(card, None) == card


def test_an_intermediate_on_its_own_line_grounds_the_step() -> None:
    # Review of #2783: "2π(0.2)" works from √(2.0/50), written on the same line: a right card
    # against a server that misread it stands (two readings).
    card = {
        "question": "A 2.0 kg mass oscillates on a spring with k = 50 N/m. Find the period.",
        "options": ["0.157 s", "0.628 s", "1.257 s", "0.314 s"],
        "answer": 2,
        "explanation": "$T = 2\\pi\\sqrt{\\frac{2.0}{50}} = 2\\pi(0.2) = 1.257$ s",
    }
    assert judged(card, Verdict(1)) == card
    restated = {**card, "explanation": "$T = 2\\pi(0.2) = 1.257$ s"}
    assert judged(restated, Verdict(1)) is None
    # The same working in plain text, its root a glyph (review of #2795).
    plain = {**card, "explanation": "T = 2π√(2.0/50) = 2π(0.2) = 1.257 s"}
    assert judged(plain, Verdict(1)) == plain
    # An intermediate written rounded (review of #2795): √(2.0/9.8) is 0.45175…
    rounded = {
        **card,
        "question": "A 2.0 m pendulum where g = 9.8 m/s². Find the period.",
        "options": ["1.419 s", "2.838 s", "2.839 s", "0.710 s"],
        "answer": 1,
        "explanation": "$T = 2\\pi\\sqrt{\\frac{2.0}{9.8}} = 2\\pi(0.45175) = 2.838$ s",
    }
    assert judged(rounded, Verdict(0)) == rounded
    # One unit off in its last figure (2.83845 is 2.838): the rounded side grounds nothing
    # (review of #2800).
    off = {
        **rounded,
        "answer": 2,
        "explanation": "$T = 2\\pi\\sqrt{\\frac{2.0}{9.8}} = 2\\pi(0.4518) = 2.839$ s",
    }
    assert judged(off, Verdict(1)) is None


@pytest.mark.parametrize(
    ("explanation", "options", "key", "moved"),
    [
        # A product written by brackets is arithmetic (review of #2795): its slip is mended
        # to the option it works out to.
        ("d = (2)(5) = 12 m", ["10 m", "12 m", "7 m", "25 m"], 1, 0),
        # Keyed to another option: only a bracket product read as arithmetic moves it.
        ("C = 2\\pi(5) = 31.42 cm", ["31.42 cm", "15.71 cm", "78.54 cm", "10 cm"], 1, 0),
    ],
)
def test_a_bracket_product_is_read_as_arithmetic(
    explanation: str, options: list[str], key: int, moved: int | None
) -> None:
    card = {"question": "Work it out from 2, 5 and r = 5 cm.", "options": options, "answer": key}
    card["explanation"] = explanation
    held = held_arithmetic(card)
    assert (held or card)["answer"] == (key if moved is None else moved)
    assert not working_misses(card)


def test_a_whole_number_key_is_no_rounding_of_a_finer_value() -> None:
    # Review of #2800: "2π(0.5) = 3 s" rounds 2.838 to a whole second; against the server's
    # 2.8 s the key "3 s" is no check.
    card = {
        "question": "A 2.0 m pendulum where g = 9.8 m/s². Find the period.",
        "options": ["2.8 s", "3 s", "1.4 s", "5.7 s"],
        "answer": 1,
        "explanation": "$T = 2\\pi\\sqrt{\\frac{2.0}{9.8}} = 2\\pi(0.5) = 3$ s",
    }
    assert judged(card, Verdict(0)) is None


# Live, 2026-12-04: a practice "Simplify 18/24" card went, for three of its options are 0.75.
_SIMPLIFY = ["$\\frac{3}{4}$", "$\\frac{2}{3}$", "$\\frac{6}{8}$", "$\\frac{9}{12}$"]


@pytest.mark.parametrize(
    ("canonical", "options", "key", "expected"),
    [
        # A key on the option written as the server writes it: a fraction in lowest terms.
        ("\\frac{3}{4}", _SIMPLIFY, 0, Verdict(0)),
        ("3/4", ["6/8", "2/3", "3/4", "9/12"], 2, Verdict(2)),
        ("x = \\frac{3}{4}", _SIMPLIFY, 0, Verdict(0)),
        # The form never picks against a key: "give it as a decimal" keys 0.75 rightly, and
        # 6/8 is as right as 3/4 for "1/4 + 1/2" (review of #2831).
        ("\\frac{3}{4}", ["0.75", "3/4", "4/3", "1"], 0, None),
        ("\\frac{3}{4}", _SIMPLIFY, 2, None),
        ("\\frac{3}{4}", _SIMPLIFY, None, None),
        # Written as none of them, or as several: still no verdict.
        ("0.75", _SIMPLIFY, 0, None),
        ("\\frac{3}{4}", ["3/4", "$\\frac{3}{4}$", "2/3", "1/2"], 0, None),
        # A measured answer is rounded: its form never picks between 53.6 g and 54 g.
        ("54 g", ["53.6 g", "54 g", "27 g", "18 g"], 1, None),
        # So is a decimal with no unit: pH 2.82 beside 2.824.
        ("pH = 2.82", ["2.82", "2.8", "2.824", "3.82"], 0, None),
    ],
)
def test_equal_options_are_told_apart_by_the_servers_form(
    canonical: str, options: list[str], key: int | None, expected: Verdict | None
) -> None:
    assert verdict(canonical, options, key) == expected


# Live, 2026-12-07 (the one long chat, turn 30): keyed 17.0% while its working came to 42.6%.
_YIELD_WORKING = (
    "n(N₂) = 28.0/28.02 = 0.999 mol, so it could make 1.998 mol NH₃. n(H₂) = 5.0/2.016 = "
    "2.480 mol, so it could make 1.654 mol NH₃; H₂ limits. Theoretical yield = 1.654 × 17.031 "
    "= 28.2 g. Percent yield = 12.0/28.2 × 100 = 42.6%."
)
_YIELDS = ["57.0%", "28.5%", "82.4%", "17.0%"]


def test_a_factor_of_more_arithmetic_names_no_option_it_rounds_to() -> None:
    # The molar mass 17.031 (g/mol), a factor in "1.654 × 17.031", is no percent yield of 17.0%.
    assert named_options(_YIELD_WORKING, _YIELDS) == set()
    card = {"question": "What is the percent yield?", "options": _YIELDS, "answer": 3}
    assert not writes_option(card, _YIELD_WORKING, 3)


@pytest.mark.parametrize(
    ("working", "options"),
    [
        # Another unit, and a factor: the molar mass names no mass (review of #2949).
        ("M = 58.44 g/mol; m = 0.5 × 58.44 = 29.22 g", ["29.2 g", "58.4 g"]),
        # A factor written with its unit: 9.81 m/s² is no answer of 9.8 m/s².
        ("a = 9.81 m/s² × 0.5279 = 5.179 m/s²", ["5.18 m/s²", "9.8 m/s²"]),
        # Rounded, stated in the option's unit: plain, TeX, a word for a sign, "° C".
        ("v = √392 = 19.799 m/s", ["19.8 m/s", "20.5 m/s"]),
        ("$v = \\sqrt{392} = 19.799\\,\\mathrm{m/s}$", ["19.8 m/s", "20.5 m/s"]),
        ("R1 = 2 Ω and R2 = 3 Ω; R = 14/3 = 4.667 ohm", ["4.67 Ω", "5.00 Ω"]),
        ("Start at 20 °C. $T_f = 20 + 5.27 = 25.27^\\circ\\mathrm{C}$", ["25.3 °C", "30.0 °C"]),
        # A fraction's value no written number holds, unit-less working, a word after it.
        ("L = 2 m, so the side is x = 2/3 m", ["0.667 m", "1.5 m"]),
        ("12.0/28.17 × 100 = 42.598", ["42.6%", "17.0%"]),
        ("= 19.799 so v is about that", ["19.8 m/s", "20.5 m/s"]),
        # The same unit spelled another way (review 2 of #2949).
        ("c = 2000/(0.5 × 10.4) = 384.6 J/kg°C", ["385 J/(kg°C)", "420 J/(kg°C)"]),
        ("θ = tan⁻¹(4/3) = 53.13 deg", ["53.1°", "36.9°"]),
        ("t = 100/45 = 2.222 hr", ["2.22 h", "4.50 h"]),
        ("a = 9.81 × 0.5279 = 5.179 m s^-2", ["5.18 m/s^2", "9.8 m/s^2"]),
    ],
)
def test_a_stated_value_names_its_option_and_no_other(working: str, options: list[str]) -> None:
    assert named_options(working, options) == {0}


def test_prose_working_with_a_factor_names_no_option_it_rounds_to() -> None:
    # The live card's working as prose, no "=": the molar mass is still no yield (review 2).
    prose = (
        "1.654 mol NH₃ times 17.031 g/mol gives 28.2 g in theory. 12.0 g out of 28.2 g is 42.6%."
    )
    card = {"question": "What is the percent yield?", "options": _YIELDS, "answer": 3}
    assert not worked_to(card, 3, prose)
