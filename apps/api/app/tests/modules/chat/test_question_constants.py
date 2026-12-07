# ruff: noqa: RUF002 -- the replies write the times sign as models do.
"""A check of the working holds it to the question's own constants and its own working.

STEM round, 2026-12-06:

- lena#33-34: "Use π = 22/7" got "Check this step: π = 3.14, not 22/7", under a reply whose
  working slipped elsewhere (22/7 × 12.25 is 38.5, not 42.914) and under the corrected 385.
- ravi#20: "A = pi r^2 = 3.14 x 25 = 78.5 cm" got "Corrected: the working slips at A = 3.14 ×
  25 … A = 78.54" beside the reply's own "Your numerical work is right".
- kofi#141: "T = 2 x 3.14 x sqrt(1.5/9.8) = 6.28 x 0.391 = 2.46 s" got "Check this step: T = 2
  × 3.14 × 0.391230 does not follow … worked again, T = 2.46 s", the same value.
- kofi#30: "v = sqrt(80 x 9.8 x tan20) = sqrt(285.4) = 16.9 m/s" got "Check this step: v =
  √285.4 does not follow … v = 16.89" under "Correct!": the student's rounded 285.4 was held
  as a given, exact as written.
"""

from __future__ import annotations

import math

import pytest

from app.modules.chat.worked.question_values import question_decimals, stated_pi, worked_results
from app.modules.chat.worked.tex_arithmetic import taking_pi_as
from app.modules.chat.worked.tex_spread import spread
from app.modules.chat.worked.working_pass import checked_working

_CYLINDER = "Find the volume of a cylinder with radius 3.5 cm and height 10 cm. Use π = 22/7."
_CYLINDER_GIVEN = (
    "**Given**  \n$r = 3.5\\,\\mathrm{cm}$  \n$h = 10\\,\\mathrm{cm}$  \n$\\pi = 22/7$  \n\n"
    "**Required**  \n$V$\n\n**Solution**\n\n**Volume of a cylinder formula**  \n"
)
# lena#33's working (qwen-3.7-flash): a slip at 42.914.
_SLIPPED = (
    _CYLINDER_GIVEN + "$V = \\pi r²h$\n\n**Substitution**  \n$V = (22/7) × (3.5)² × 10$  \n"
    "$V = (22/7) × 12.25 × 10$  \n$V = 42.914... × 10$  \n$V = 429.143$\n\n**Answer**\n\n"
    "```answer\nverified: false\nV = 429.14\\,\\mathrm{cm}^{3}\n```\n"
)
# lena#34's working, put right.
_RIGHT = (
    _CYLINDER_GIVEN + "$V = \\pi r^2 h$\n\n**Substitution**  \n"
    "$V = \\frac{22}{7} \\times (3.5)^2 \\times 10$  \n$V = \\frac{22}{7} \\times 12.25 \\times 10$"
    "\n\n**Simplification**  \nNote that $12.25 / 7 = 1.75$.  \n$V = 22 \\times 1.75 \\times 10$  \n"
    "$22 \\times 1.75 = 38.5$  \n$V = 38.5 \\times 10$  \n$V = 385$\n\n**Answer**\n\n"
    "```answer\nverified: false\nV = 385\\,\\mathrm{cm}^{3}\n```\n"
)
_CIRCLE = "circle radius 5 cm. my work: A = pi r^2 = 3.14 x 25 = 78.5 cm"
_CIRCLE_REPLY = (
    "**Given**  \n$r = 5\\,\\mathrm{cm}$  \n\n**Required**  \n$A$ (area)\n\n**Solution**\n\n"
    "**Circle area formula**  \n$A = \\pi r^2$\n\n**Substitution**  \n$A = \\pi \\times 5^2$  \n"
    "$A = 3.14 \\times 25$  \n$A = 78.5\\,\\mathrm{cm^2}$\n\n**Answer**\n\n"
    "```answer\nverified: false\nA = 78.5\\,\\mathrm{cm}^{2}\n```\n\n"
    "Your numerical work is right, but the unit should be **cm²**, not cm.\n"
)
_PENDULUM = "check my work: pendulum 1.5 m, T = 2 x 3.14 x sqrt(1.5/9.8) = 6.28 x 0.391 = 2.46 s"
_PENDULUM_REPLY = (
    "**Given**  \n$L = 1.5\\,\\mathrm{m}$  \n$g = 9.8\\,\\mathrm{m/s²}$  \n\n**Required**  \n"
    "$T$ (period)\n\n**Solution**\n\n**Period of a simple pendulum formula**  \n"
    "$T = 2\\pi\\sqrt{\\frac{L}{g}}$\n\n**Substitution**  \n$T = 2\\pi\\sqrt{\\frac{1.5}{9.8}}$  \n"
    "$T = 2 \\times 3.14 \\times 0.391230$  \n$T = 2.45692\\,\\text{s} \\approx 2.46\\,\\text{s}$"
    "\n\n**Answer**\n\n```answer\nverified: false\n2.46\\,\\mathrm{s}\n```\n\n"
    "Your answer is right: $6.28 \\times 0.391 = 2.46$ s.\n"
)
_BANKED = "v = sqrt(80 x 9.8 x tan20) = sqrt(285.4) = 16.9 m/s, so D"
_BANKED_REPLY = (
    "Correct!\n$v = \\sqrt{rg\\tan\\theta}$ — that matches **D**.  \n"
    "$v = \\sqrt{80 \\times 9.8 \\times \\tan 20^\\circ}$  \n$v = \\sqrt{285.4}$  \n"
    "$v \\approx 16.9\\,\\mathrm{m/s}$\n\nWant another one, this time with friction on a banked "
    "curve?\n"
)


def _checked(reply: str, question: str) -> str:
    return checked_working(reply, question, school=True, laid_out=True, decimal_comma=False)


@pytest.mark.parametrize(
    ("question", "pi"),
    [
        (_CYLINDER, 22 / 7),
        ("Take \\pi = \\frac{22}{7}.", 22 / 7),
        (_CIRCLE, 3.14),
        (_PENDULUM, 3.14),
        ("Use π ≈ 3.142 throughout.", 3.142),
        # No approximation of π, or a number that is no rounding of it.
        ("Find the area of a circle of radius 5 cm.", None),
        ("A rod 3.1 m long.", None),
        # A 3.14 the question only gives is a length or an angle, never π (review of #2896).
        ("A circle has radius 3.14 cm. Find its area.", None),
        ("Convert 3.14 rad to degrees.", None),
        # A told value that names no π is no π for the working (review of #2896).
        ("Take 3.14 m as the circumference; find the radius.", None),
        # The phone's ² key and a middle dot (review of #2896).
        ("my work: A = πr² = 3.14 × 5² = 78.5 cm", 3.14),
        ("my work: A = pi r^2 = 3.14·25 = 78.5 cm", 3.14),
    ],
)
def test_the_question_s_own_pi(question: str, pi: float | None) -> None:
    found = stated_pi(question)
    assert found == pi if pi is None else math.isclose(found or 0, pi)


@pytest.mark.parametrize(
    ("question", "results"),
    [
        (_BANKED, {"285.4", "16.9"}),
        (_PENDULUM, {"6.28", "0.391", "2.46"}),
        ("check: Q = 0.4 x 900 x 125 = 45000 J", {"45000"}),
        # Values named are givens; an equation's sides are the problem's.
        ("A 2 kg ball, g = 9.8 m/s^2, falls 5 m.", set()),
        ("Solve 2x + 5 = 21", set()),
        ("density = volume/mass = 50/400 = 0.125 g/cm3", {"0.125"}),
        # A side with a quantity's letters states, never works out, and the givens after
        # "with" or "where" are no results (review of #2896).
        ("a^2 + b^2 = c^2 with a = 3.6 cm, b = 4.8 cm", set()),
        ("E = mc^2 where m = 0.25 kg", set()),
        # Only the working's own numbers, and none the question also writes as a given.
        ("F = 2.5 x 9.8 = 24.5 N at an angle of 30.5°", {"24.5"}),
        ("F = 2.5 x 9.8 = 24.5, a = 24.5/2.5 = 9.8", set()),
        ("my work: A = πr² = 3.14 × 5² = 78.5 cm", {"78.5"}),
    ],
)
def test_the_results_the_question_s_own_working_reaches(question: str, results: set[str]) -> None:
    assert worked_results(question) == results


@pytest.mark.parametrize(
    ("reply", "question"),
    [(_RIGHT, _CYLINDER), (_CIRCLE_REPLY, _CIRCLE), (_PENDULUM_REPLY, _PENDULUM)],
    ids=["lena-34", "ravi-20", "kofi-141"],
)
def test_working_on_the_question_s_own_pi_is_no_slip(reply: str, question: str) -> None:
    checked = _checked(reply, question)
    assert "Check" not in checked and "Corrected" not in checked
    assert "3.14, not" not in checked


def test_a_student_s_rounded_result_is_no_slip() -> None:
    """kofi#30: the student's √285.4 rounds √285.36; it was held as a given."""
    checked = _checked(_BANKED_REPLY, _BANKED)
    assert "Check" not in checked and "Corrected" not in checked


def test_the_real_slip_is_named_not_the_stated_pi() -> None:
    """lena#33: the note names the working's slip (V = 385), never π = 22/7."""
    checked = _checked(_SLIPPED, _CYLINDER)
    assert "\\pi = 3.14" not in checked and "not $22/7$" not in checked
    assert "V = 385" in checked


def test_a_card_on_the_stated_pi_stands() -> None:
    """ "Use pi = 3.14": 3.14 × 144 = 452.16 is the card, never π × 144 = 452.39."""
    reply = (
        _CIRCLE_REPLY.replace("5^2", "12^2")
        .replace("3.14 \\times 25", "3.14 \\times 144")
        .replace("78.5", "452.16")
    )
    checked = _checked(reply, "Find the area of a circle of radius 12 cm. Use pi = 3.14")
    assert "A = 452.16\\,\\mathrm{cm}^{2}" in checked
    assert "Check" not in checked and "Corrected" not in checked


def test_without_a_stated_pi_the_card_is_held_to_pi() -> None:
    """No approximation in the question: the card is π's value, as before."""
    checked = _checked(_CIRCLE_REPLY, "Find the area of a circle of radius 5 cm.")
    assert "A = 78.54\\,\\mathrm{cm}^{2}" in checked


def test_a_result_of_the_question_s_working_is_no_exact_decimal() -> None:
    """kofi#30: 285.4 is the student's rounding; 80 and 9.8 stay givens."""
    assert question_decimals(_BANKED) == {"9.8"}


def test_a_length_of_3_14_leaves_pi_exact() -> None:
    """Review of #2896: "radius 3.14 cm" took π as 3.14, and the right A = π × 3.14² = 30.97
    got "Corrected … 30.96"."""
    reply = (
        "**Given**  \n$r = 3.14\\,\\mathrm{cm}$\n\n**Required**  \n$A$\n\n**Solution**\n\n"
        "**Substitution**  \n$A = \\pi \\times 3.14^2$  \n$A = 30.97\\,\\mathrm{cm^2}$\n\n"
        "**Answer**\n\n```answer\nverified: false\nA = 30.97\\,\\mathrm{cm}^{2}\n```\n"
    )
    checked = _checked(reply, "A circle has radius 3.14 cm. Find its area.")
    assert "Check" not in checked and "Corrected" not in checked
    assert "A = 30.97" in checked


def test_an_equation_s_givens_stay_exact() -> None:
    """Review of #2896: "a^2 + b^2 = c^2 with a = 3.6 cm" made 3.6 a result, and the slip at
    3.6² = 13.2 went unchecked."""
    reply = (
        "**Given**  \n$a = 3.6\\,\\mathrm{cm}$  \n$b = 4.8\\,\\mathrm{cm}$\n\n**Solution**\n\n"
        "$c^2 = 3.6^2 + 4.8^2$  \n$c^2 = 13.2 + 23.04$  \n$c^2 = 36.24$\n"
    )
    checked = _checked(reply, "a^2 + b^2 = c^2 with a = 3.6 cm, b = 4.8 cm. Find c.")
    assert "36.24" not in checked


def _plain(reply: str, question: str) -> None:
    checked = _checked(reply, question)
    assert "Check" not in checked and "Corrected" not in checked
    assert checked.strip() == reply.strip()


def test_a_line_on_pi_itself_beside_the_stated_pi_is_no_slip() -> None:
    """Review of #2896: "With π itself: A = π × 25 = 78.54" got "worked again, A = 78.50"."""
    reply = (
        "**Solution**\n\n$A = 3.14 \\times 25 = 78.5\\,\\mathrm{cm^2}$\n\n"
        "With π itself: $A = \\pi \\times 25 = 78.54\\,\\mathrm{cm^2}$\n\n**Answer**\n\n"
        "```answer\nverified: false\nA = 78.5\\,\\mathrm{cm}^{2}\n```\n"
    )
    _plain(reply, _CIRCLE)


def test_a_card_on_the_stated_pi_is_no_slip() -> None:
    """Review of #2896: "A = π × 144" with the card 452.16, under "Use π = 3.14", got "Check
    the answer: π × 144 = 452.39"."""
    reply = (
        "**Solution**\n\n$A = \\pi r^2$  \n$A = \\pi \\times 144$\n\n**Answer**\n\n"
        "```answer\nverified: false\nA = 452.16\n```\n"
    )
    _plain(reply, "Find the area of a circle with radius 12. Use π = 3.14.")


@pytest.mark.parametrize(
    ("reply", "question"),
    [
        (
            "$x = 4\\cos(\\pi/3) = 4 \\times 0.5000 = 2.000$\n",
            "x = 4 cos(πt/3). Find x at t = 1 s. Use π = 3.14.",
        ),
        ("$y = \\sin(\\pi/6) = 0.5000$\n", "y = sin(πt/6). Find y at t = 1. Use π = 22/7."),
    ],
)
def test_an_angle_of_pi_is_pi_itself(reply: str, question: str) -> None:
    """Review of #2896: cos(π/3) under "Use π = 3.14" was rewritten to 0.5005."""
    assert "0.500" in _checked(reply, question)
    _plain(reply, question)


@pytest.mark.parametrize(
    "question",
    ["my work: A = πr² = 3.14 × 5² = 78.5 cm", "my work: A = pi r^2 = 3.14·25 = 78.5 cm"],
)
def test_ravi_20_written_with_the_phone_s_keys(question: str) -> None:
    """Review of #2896: ravi#20 with ² or · still got "worked again, A = 78.54"."""
    checked = _checked(_CIRCLE_REPLY, question)
    assert "Check" not in checked and "Corrected" not in checked


def test_a_card_on_pi_itself_under_a_stated_pi_is_no_slip() -> None:
    """The other way round: 452.39, π itself's, under "Use π = 3.14" is no slip."""
    reply = (
        "**Solution**\n\n$A = \\pi r^2$  \n$A = \\pi \\times 144$  \n$A = 452.39$\n\n"
        "**Answer**\n\n```answer\nverified: false\nA = 452.39\n```\n"
    )
    _plain(reply, "Find the area of a circle with radius 12. Use π = 3.14.")


@pytest.mark.parametrize("expression", ["pi*25", "rcos(pi/3)*4"])
def test_a_range_takes_pi_as_its_value_does(expression: str) -> None:
    """Review of #2896: the chain's reach (``tex_spread``) took π itself while its value took
    the question's, and the gap read as rounding."""
    with taking_pi_as(3.14):
        assert spread(expression, lambda _number: False) == 0.0
