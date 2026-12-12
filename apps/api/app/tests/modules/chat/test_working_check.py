"""The arithmetic in working the model wrote itself is recomputed, never guessed at."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.working_approximations import corrected_approximations
from app.modules.chat.worked.working_check import (
    is_worked_solution,
    working_note,
    wrong_steps,
)
from app.modules.chat.worked.working_systems import unheld_equations


@pytest.mark.parametrize(
    ("reply", "slip"),
    [
        # A slip, with or without units around the numbers.
        ("$3.2 \\times 4.5 = 14.8$", ("3.2 \\times 4.5", "14.8")),
        (
            "$v = 3\\,\\text{m/s}^2 \\times 5\\,\\text{s} = 18\\,\\text{m/s}$",
            ("3\\,\\text{m/s}^2 \\times 5\\,\\text{s}", "18\\,\\text{m/s}"),
        ),
        ("$2(8) + 5 = 22$", ("2(8) + 5", "22")),
        (
            "$6.02 \\times 10^{23} \\times 2 = 1.5 \\times 10^{24}$",
            ("6.02 \\times 10^{23} \\times 2", "1.5 \\times 10^{24}"),
        ),
        ("$1,500 \\times 2 = 3,100$", ("1,500 \\times 2", "3,100")),
        ("$\\frac{12}{4} = 4$", ("\\frac{12}{4}", "4")),
    ],
)
def test_wrong_steps_finds_a_slip(reply: str, slip: tuple[str, str]) -> None:
    steps = wrong_steps(reply)
    assert [(step.left, step.shown) for step in steps] == [slip]


@pytest.mark.parametrize(
    "reply",
    [
        # Right, or rounded as a student would round.
        "$3.2 \\times 4.5 = 14.4$",
        "$9.81 \\times 2.02 = 19.8$",
        "$v = \\sqrt{2 \\times 9.81 \\times 20} = 19.8\\,\\text{m/s}$",
        "$t = \\frac{2 \\times 20}{9.81} \\approx 4.1$",
        "$\\frac{1000}{3} = 333$",
        "$6.02 \\times 10^{23} \\times 2 = 1.204 \\times 10^{24}$",
        "$E = 3.98\\times10^{-19} / 1.602\\times10^{-19} = 2.48$",
        # Not arithmetic: a variable, a unit conversion, a prefix step, a word between.
        "$2x + 5 = 21$",
        "$7200 \\text{ m} = 7.2\\,\\text{km}$",
        "$2 \\times 2.26\\times10^6\\,\\text{J} = 4.5\\,\\text{MJ}$",
        "$mL = 2 \\times 2.26\\times10^6 \\approx 4.5$ MJ",
        "$x = 2 \\text{ and } (3)^{2} - 5 (3) + 6 = 0$",
        "$15\\% \\text{ of } 80 = 12$",
        "$\\sin 30^\\circ = 0.5$",
        "$x = \\frac{-b \\pm \\sqrt{b^2-4ac}}{2a}$",
        # A power too big to compute, inline code and a code block.
        "$2^{1000000} = 5$",
        "Type `$2 + 2 = 5$` to see the error.",
        "```python\nprint('$2 + 2 = 5$')\n```",
    ],
)
def test_wrong_steps_leaves_right_or_unreadable_working(reply: str) -> None:
    assert wrong_steps(reply) == []


def test_working_note_names_the_first_slip_in_its_own_units() -> None:
    reply = (
        "**Substitution**\n$a = 3\\,\\text{m/s}^2 \\times 5\\,\\text{s} = 18\\,\\text{m/s}$\n"
        "$s = 18 \\times 2 = 37$\n\n**Answer**\n$s = 37\\ \\text{m}$"
    )
    assert working_note(reply) == (
        "Check this step: $3\\,\\text{m/s}^2 \\times 5\\,\\text{s} = 15\\,\\text{m/s}$, "
        "not $18\\,\\text{m/s}$. The lines after it depend on it."
    )


def test_working_note_rounds_a_tie_up_as_a_class_does() -> None:
    # 0.5 * 0.25 is 0.125: to the two places shown, 0.13, not the 0.12 of ties-to-even.
    assert working_note("$0.5 \\times 0.25 = 0.15$") == (
        "Check this step: $0.5 \\times 0.25 = 0.13$, not $0.15$. The lines after it depend on it."
    )


def test_working_note_shows_an_expressions_value_to_its_own_places() -> None:
    """The ramp turn (QA chat, 2026-12-09): 10 - 9.81 - 3.398288 is -3.208288, written
    -3.198288. "= -1.60, not \\frac{-3.198288}{2}" named two values that both round to -1.60."""
    reply = (
        "**Substitution**\n"
        "$a = \\frac{10 - 9.81 - 3.398288}{2}$\n"
        "$a = \\frac{-3.198288}{2}$\n"
        "$a = -1.599144$\n\n**Answer**\n$a = -1.60$"
    )
    note = working_note(reply)
    assert note is not None
    assert "-1.604144" in note and "\\frac{-3.198288}{2}" in note


@pytest.mark.parametrize(
    ("value", "shown", "written"),
    [
        (-1.604144, r"\frac{-3.198288}{2}", "-1.604144"),
        # A tiny value keeps its figures; a huge one, or one in powers of ten, its usual form.
        (2.5e-5, r"\frac{0.005}{200}", "0.0000250"),
        (3.98e20, r"3.98123 \times 10^{20}", None),
        (123456789012.5, r"\frac{246913578025.125}{2}", None),
        (1.5, r"\frac{3.0}{2}", "1.50"),
        (1413.0947, r"\frac{3.0 \times 10^{3}}{2.123}", None),
        # Thousands commas as the reply writes them (review).
        (1234.5678, r"1{,}234.5 + 0.0678", "1,234.5678"),
        # A decimal comma counts its places, and is no thousands mark (review of #2981).
        (-1.604144, r"-3{,}198288 \div 2", "-1.604144"),
        # A value between -1 and 0 keeps its sign beside a thousands comma.
        (-0.604144, r"1,000.5 - 1,001.104144", "-0.604144"),
    ],
)
def test_precise_like_writes_only_what_a_value_can_show(
    value: float, shown: str, written: str | None
) -> None:
    from app.modules.chat.worked.working_numbers import precise_like, shown_like

    assert precise_like(value, shown) == (written or shown_like(value, shown))


def test_an_explanation_with_the_slip_still_gets_its_note() -> None:
    """The reply's own wrong "1.60" is not the right value at the note's places (review of
    #2981): the slip is named."""
    from app.modules.chat.worked.working_pass import _checked_sums

    text = (
        "Here's why: $a = \\frac{10 - 9.81 - 3.398288}{2} = \\frac{-3.198288}{2} = -1.599144$, "
        "so about 1.60 m/s² down the slope."
    )
    assert "-1.604144" in _checked_sums(text, "")


def test_a_slip_quoted_beside_its_right_value_stands() -> None:
    """ "1.73" beside a slip that comes to 1.23 is the right value, though the note would
    write 1.734 (review of #2981)."""
    from app.modules.chat.worked.working_pass import _checked_sums

    text = (
        "Many students write $\\frac{2.468 + 1}{2} = \\frac{2.468}{2}$. The right value is "
        "$1.73$, not $1.23$."
    )
    assert _checked_sums(text, "") == text


def test_working_note_is_none_when_the_working_adds_up() -> None:
    assert working_note("**Answer**\n$3 \\times 5 = 15$") is None


@pytest.mark.parametrize(
    ("reply", "worked"),
    [
        ("**Given**\n$m = 2$\n\n**Answer**\n$4$", True),
        ("**1. Subtract 5 from both sides**\n$2x = 12$", True),
        ("Is $3 \\times 4 = 13$? No, it's 12.", False),
    ],
)
def test_is_worked_solution(reply: str, worked: bool) -> None:
    assert is_worked_solution(reply) is worked


# A Grade 10 long-jump answer (2026-10-30): t = 3.5/9.8 = 0.36 s, then 2 x 0.36 = 0.71 s
# with the unrounded 0.357 carried. Flagged "0.72, not 0.71", it told a student a right
# answer was broken.
def test_a_line_built_on_a_rounded_result_carries_its_rounding() -> None:
    reply = "$t = \\frac{3.5}{9.8}$\n$t = 0.36\\ \\text{s}$\n\n$t_{flight} = 2 \\times 0.36 = 0.71$"
    assert wrong_steps(reply) == []


@pytest.mark.parametrize(
    "reply",
    [
        # A given is exact as written: only an earlier result is rounded.
        "$3.2 \\times 4.5 = 14.8$",
        # The earlier result's rounding is not enough to reach a real slip.
        "$t = 0.36$\n$2 \\times 0.36 = 0.75$",
        "$x = 4.5$\n$3.2 \\times 4.5 = 14.8$",
    ],
)
def test_a_slip_beyond_the_carried_rounding_is_still_one(reply: str) -> None:
    assert wrong_steps(reply)


# Review: a given is exact, and so is an exact result; only a rounded one carries slack.
@pytest.mark.parametrize(
    "reply",
    [
        "**Given** $m = 3.2\\ \\text{kg}$ $a = 4.5$ $F = 3.2 \\times 4.5 = 14.8$",
        "**Given** $I = 0.2\\ \\text{A}$ $R = 12 / 0.2 = 55$",
        "$I = 6/30 = 0.2$ then $R = 12/0.2 = 55$",
        "$v = 2.5$ $KE = 0.5 \\times 4 \\times 2.5^2 = 13.0$",
    ],
)
def test_a_given_or_exact_result_carries_no_rounding(reply: str) -> None:
    assert wrong_steps(reply)


def test_a_name_solved_then_rounded_carries_its_rounding() -> None:
    reply = "$t = \\frac{3.5}{9.8}$\n$t = 0.36\\ \\text{s}$\n$t_{f} = 2 \\times 0.36 = 0.71$"
    assert wrong_steps(reply) == []


# Second review: a step is checked against the exact value an earlier rounded result had,
# and a result is rounded only when it is within half its last place of that value.
@pytest.mark.parametrize(
    "reply",
    [
        "$t = \\frac{3.5}{9.8} = 0.357 \\approx 0.36$ then $2 \\times 0.36 = 0.71$",
        "$t = \\frac{3.5}{9.8} = 0.357$\n$= 0.36$ then $2 \\times 0.36 = 0.71$",
    ],
)
def test_a_rounding_chain_carries_its_exact_value(reply: str) -> None:
    assert wrong_steps(reply) == []


@pytest.mark.parametrize(
    "reply",
    [
        # 36 on the shown 0.3, 34.3 on the exact 2/7: 40 is neither.
        "$t = 2/7 = 0.3$ then $d = 120 \\times 0.3 = 40$",
        "$x = 1/3 = 0.3$ then $1000 \\times 0.3 = 349$",
        # A name reused in a later part holds a new value, not a rounding of the old one.
        "$I = \\frac{6}{20}$ $I = 0.3$ part b $I = 0.2$ then $R = 12/0.2 = 55$",
    ],
)
def test_a_slip_on_a_rounded_result_is_still_one(reply: str) -> None:
    assert wrong_steps(reply)


# Third review: only a decimal result is carried, never a whole number or an exponent, and
# a later given with the same digits is that given.
@pytest.mark.parametrize(
    "reply",
    [
        "$n = 9/4 = 2$ then $m = 2\\ \\text{kg}$ $F = 2 \\times 4.5 = 10$",
        "$n = 9/4 = 2$ then $0.5 \\times 4 \\times 3^2 = 23.7$",
        "$t = 1/3 = 0.3$ part b $\\mu = 0.3$ then $0.3 \\times 50 = 16.7$",
    ],
)
def test_a_carried_value_stays_with_its_own_result(reply: str) -> None:
    assert wrong_steps(reply)


# Live, 2026-11-21: hard geometry replies whose working slipped where the old check could
# not see (a root, a function of degrees, a name worked out on two lines, an exact form).
@pytest.mark.parametrize(
    ("reply", "left", "value"),
    [
        (
            "**Substitution**\n$L = \\frac{1}{21} \\sqrt{(6)(14)(28)(48)}$\n"
            "$L = \\frac{1}{21} \\sqrt{279552}$\n$L = \\frac{1}{21} \\times 528.915$",
            "\\frac{1}{21} \\sqrt{(6)(14)(28)(48)}",
            16.0,
        ),
        (
            "$\\text{Area}(ABC) = \\sqrt{11375}$\n$\\text{Area}(ABC) = 25\\sqrt{73}\\ \\text{cm}^2$",
            "\\sqrt{11375}",
            106.6536,
        ),
        ("$a = 10 \\sin 30° \\times 2 = 12$", "10 \\sin 30° \\times 2", 10.0),
        ("$A = \\pi (6)^2 = 112$", "\\pi (6)^2", 113.0973),
    ],
)
def test_a_slip_through_a_root_a_sine_or_a_name_s_next_line_is_found(
    reply: str, left: str, value: float
) -> None:
    steps = wrong_steps(reply)
    assert steps and steps[0].left == left and steps[0].value == pytest.approx(value, rel=1e-4)


@pytest.mark.parametrize(
    "reply",
    [
        "$x = \\frac{4 + 2}{2}$\n$x = 3$\n$x = \\frac{4 - 2}{2}$\n$x = 1$",
        "$x = 1$\n$x = 3$",
        # Two statements in one line, then each alone (live, 2026-11-21: "√36 = 6, not 10").
        "$l_{maj} = 2(10) = 20, l_{min} = 2(6) = 12$\n$l_{maj} = 20$\n$l_{min} = 12$",
        # Two roots as expressions on consecutive lines (review, #2520).
        "$x = \\frac{4 + 2}{2}$\n$x = \\frac{4 - 2}{2}$",
        "$x = \\frac{-b \\pm \\sqrt{16}}{2}$\n$x = \\frac{6 + 4}{2}$",
        "$m_b = \\frac{1}{2}\\sqrt{592}$\n$m_b = \\frac{1}{2}\\sqrt{16 \\times 37}$\n$m_b = 2\\sqrt{37}$",
        "$h = 40 \\tan 35° = 28.01$ m",
        "$A = 36\\pi$\n$A \\approx 113.10$",
        "$R = \\frac{17 \\times 25 \\times 28}{4 \\times 210} = \\frac{85}{6}$",
        # A unit converted, and a constant substituted (physics, live 2026-11-21).
        "$7.35981 \\times 10^{-20}\\,\\mathrm{J} = 0.459363\\,\\mathrm{eV}$",
        "$d = 0.98\\,\\mathrm{c} \\times 11.056\\,\\mathrm{\\mu s} = 0.98 \\times 299,792,458\\,"
        "\\mathrm{m/s} \\times 11.056 \\times 10^{-6}\\,\\mathrm{s}$",
    ],
)
def test_working_that_adds_up_is_never_flagged(reply: str) -> None:
    assert wrong_steps(reply) == []


@pytest.mark.parametrize(
    ("reply", "fixed"),
    [
        (
            "is **$\\frac{\\sqrt{65}}{8}\\ \\text{cm}$** (approximately **0.999 cm**).",
            "is **$\\frac{\\sqrt{65}}{8}\\ \\text{cm}$** (approximately **1.008 cm**).",
        ),
        (
            "**$2(\\sqrt{10} + \\sqrt{13} + \\sqrt{17})$ units** (approximately **19.13 units**)",
            "**$2(\\sqrt{10} + \\sqrt{13} + \\sqrt{17})$ units** (approximately **21.78 units**)",
        ),
        (
            "**$2\\sqrt{37}\\ \\text{cm}$** (approx. $12.16\\ \\text{cm}$)",
            "**$2\\sqrt{37}\\ \\text{cm}$** (approx. $12.17\\ \\text{cm}$)",
        ),
    ],
)
def test_a_decimal_given_for_an_exact_value_is_written_right(reply: str, fixed: str) -> None:
    assert corrected_approximations(reply) == fixed


@pytest.mark.parametrize(
    "reply",
    [
        "**$2\\sqrt{30}$ cm** (approx. **10.95 cm**)",
        "$84 - 16\\pi$ cm² (approximately $33.73$ cm²)",
        "$x = 7.32$ (approximately 7.3)",
        "```text\n$\\sqrt{2}$ (approximately 9.9)\n```",
    ],
)
def test_a_right_decimal_or_one_of_a_rounded_value_stays(reply: str) -> None:
    assert corrected_approximations(reply) == reply


_KIRCHHOFF = (
    "**Substitution**\n$10 - 2I_1 - 6(I_1 + I_2) = 0$\n$8I_1 + 6I_2 = 10$\n"
    "$6 - 4I_2 - 6(I_1 + I_2) = 0$\n$6I_1 + 10I_2 = 6$\n"
    "$I_1 = \\frac{15}{13} A$\n$I_2 = \\frac{1}{13} A$\n**Answer**\n"
)


def test_one_relation_in_two_forms_is_no_system() -> None:
    """Review (#2685): r/d = π/180 and r = d * π/180 in (a), d = r * 180/π in (b), under
    any headings: one relation of r and d, never a system their two values must hold."""
    reply = (
        "### 150° in radians\n\n$\\frac{r}{d} = \\frac{\\pi}{180}$\n$r = d \\times \\frac{\\pi}{180}$\n"
        "$r = \\frac{5\\pi}{6}$\n\n---\n\n### 5π/4 in degrees\n\n$d = r \\times \\frac{180}{\\pi}$\n"
        "$d = 225$\n"
    )
    assert unheld_equations(reply) == []
    labels = reply.replace("### ", "**Part a: ", 1).replace("### ", "**Part b: ")
    assert unheld_equations(labels) == []


def test_a_system_under_step_headings_is_still_held() -> None:
    """Review (#2685): equations under "### Step 1" and values under "### Step 2"."""
    reply = (
        "### Step 1: Write the equations\n$8I_1 + 6I_2 = 10$\n$6I_1 + 10I_2 = 6$\n\n"
        "### Step 2: Solve\n$I_1 = \\frac{15}{13} A$\n$I_2 = \\frac{1}{13} A$\n"
    )
    assert unheld_equations(reply)


def test_a_rule_before_the_answer_keeps_the_system_whole() -> None:
    """Review: a reply may rule a line before its Answer; that is no new part."""
    reply = _KIRCHHOFF.replace("$I_1 =", "\n---\n\n$I_1 =", 1)
    assert unheld_equations(reply)


def test_values_that_do_not_satisfy_the_reply_s_own_equations_are_named() -> None:
    """Live (2026-11-21): two batteries in parallel, the equations right and the values
    15/13 A and 1/13 A satisfying neither (they are 1.45 A and -0.27 A)."""
    unheld = unheld_equations(_KIRCHHOFF)
    assert unheld and unheld[0].values == pytest.approx({"I_1": 15 / 13, "I_2": 1 / 13})
    note = working_note(_KIRCHHOFF)
    assert note is not None and "do not satisfy" in note and "I_1 = 1.15" in note


@pytest.mark.parametrize(
    "reply",
    [
        # The same system, solved right.
        "$8I_1 + 6I_2 = 10$\n$6I_1 + 10I_2 = 6$\n$I_1 = \\frac{16}{11}$\n$I_2 = -\\frac{3}{11}$",
        # A formula with units, and a value given in its unit.
        "$V_1 = 7.2\\,\\mathrm{V}$\n$V = 12$\n$V_1 + V_2 = V$\n$V_2 = 4.8\\,\\mathrm{V}$",
        # Values in different units (live, 2026-11-21: r in m, h in km).
        "$r = R_E + h$\n$r = 6770000\\,\\mathrm{m}$\n$R_E = 6370000\\,\\mathrm{m}$\n"
        "$h = 400\\,\\mathrm{km}$",
        # One unknown: a plain step, not a system.
        "$2x + 3 = 7$\n$x = 2$",
        # A name given two values (two roots) is no single value to hold.
        "$x + y = 5$\n$x = 1$\n$x = 3$\n$y = 4$",
        # Two parts that name their quantities alike (maths QA round, 2026-12-02): r and d
        # are 150° in radians in (a) and 5π/4 in degrees in (b), each formula written twice.
        "**(a) Equivalent in radians**\n\n$r = d \\times \\frac{\\pi}{180}$\nSolve for $r$\n"
        "$r = d \\times \\frac{\\pi}{180}$\n\n**Substitution**\n$r = 150 \\times \\frac{\\pi}{180}$\n"
        "$r = \\frac{5\\pi}{6}$\n\n---\n\n**(b) Equivalent in degrees**\n\n"
        "$d = r \\times \\frac{180}{\\pi}$\nSolve for $d$\n$d = r \\times \\frac{180}{\\pi}$\n\n"
        "**Substitution**\n$d = \\frac{5\\pi}{4} \\times \\frac{180}{\\pi}$\n$d = 225$",
        # One formula written twice, its spacing aside, is no system of two equations: only
        # the dedupe keeps this one quiet (review, #2685).
        "$x + y = 5$\n$x+y = 5$\n$x = 4$\n$y = 2$",
    ],
)
def test_values_that_hold_or_cannot_be_held_say_nothing(reply: str) -> None:
    assert unheld_equations(reply) == []


def test_a_decimal_in_another_unit_is_a_conversion_never_corrected() -> None:
    """Review (#2520): "√2/2 m (approximately 70.7 cm)" converts; 0.71 cm would be wrong."""
    reply = "**Answer**\n\nThe side is $\\frac{\\sqrt{2}}{2}\\ \\text{m}$ (approximately 70.7 cm)."
    assert corrected_approximations(reply) == reply
    hours = "It takes $\\frac{1}{3}\\ \\text{hr}$ (approximately 20 min)."
    assert corrected_approximations(hours) == hours
    # The same unit both sides is still held: √65/8 cm is 1.008 cm.
    same = "The radius is $\\frac{\\sqrt{65}}{8}$ cm (approximately 0.999 cm)."
    assert "1.008 cm" in corrected_approximations(same)


def test_values_in_code_are_no_values_of_the_working() -> None:
    """Review (#2520): a code fence or inline code naming an unknown is not the reply's value."""
    reply = (
        "$x + y = 5$ and $x - y = 1$, so $x = 3$ and $y = 2$.\n\n"
        "```python\n# $x = 99$\n```\n\nIn code, `$y = 7$`."
    )
    assert unheld_equations(reply) == []


def test_two_values_on_one_line_are_both_read() -> None:
    """Review (#2520): "$I_1 = 15/13, I_2 = 1/13$" gives both unknowns their values."""
    reply = (
        "$8I_1 + 6I_2 = 10$ and $6I_1 + 10I_2 = 6$, so $I_1 = \\frac{15}{13}, I_2 = \\frac{1}{13}$."
    )
    unheld = unheld_equations(reply)
    assert unheld and set(unheld[0].values) == {"I_1", "I_2"}


def test_a_slip_between_exact_values_is_noted_to_two_places() -> None:
    """Review (#2520): an exact right side has no places of its own; never "= 0"."""
    note = working_note("**Solution**\n\n$\\frac{\\sqrt{3}}{4} = \\frac{\\sqrt{3}}{2}$")
    assert note is not None and "= 0.43" in note


@pytest.mark.parametrize(
    "reply",
    [
        # Words between: the decimal is another value's.
        "**Answer**\n\nUsing $\\sqrt{3}$, the height is approximately 8.66.",
        # Powers of ten, a percent, degrees, a long unit word: no decimal of the exact value.
        "So $\\frac{1}{6000}$ (approximately $1.67 \\times 10^{-4}$).",
        "That is $\\frac{1}{12}$ (approximately 8%).",
        "The angle is $\\frac{\\pi}{6}\\ \\text{rad}$ (approximately 30°).",
        "It takes $\\frac{1}{3}\\ \\text{hr}$ (approximately 20 minutes).",
        # A function is no unit: ln 2 is 0.693.
        "**Answer**\n\nThe value is $\\operatorname{ln}(2)$ (approximately 0.693).",
    ],
)
def test_a_decimal_that_is_not_the_exact_value_s_own_is_left_alone(reply: str) -> None:
    """Review (#2520): each of these was rewritten to a wrong number."""
    assert corrected_approximations(reply) == reply


@pytest.mark.parametrize(
    "reply",
    [
        # Another case of the same name, its value reached on the line before.
        "**Substitution**\n\nFor the first resistor, $P = 2^2 \\times 5 = 20\\ \\text{W}$.\n"
        "For the second resistor, $P = 3^2 \\times 5 = 45\\ \\text{W}$.",
        # A rounded value carried to the next line.
        "**Substitution**\n\n$t = \\frac{3.5}{9.8} = 0.36\\ \\text{s}$\n$d = 2 \\times 0.36$\n"
        "$d = 0.71\\ \\text{m}$",
        # A conversion between units of one measure.
        "**Steps**\n\n$\\pi\\ \\text{rad} = 180\\ \\text{deg}$",
        "**Steps**\n\n$\\theta = \\frac{\\pi}{3}\\ \\text{rad} = 60\\ \\text{deg}$",
        "**Steps**\n\n$E = 3 \\times 1.602 \\times 10^{-19}\\,\\mathrm{J} = 3\\,\\mathrm{eV}$",
        # A function, not a unit.
        "**Steps**\n\n$2\\operatorname{ln}(3) \\approx 2.20$",
        # "2k" is a product: x and y are not 2 and 3.
        "**Steps**\n\nLet $x = 2k$ and $y = 3k$. Substitute into $x + y = 15$: $5k = 15$, so "
        "$k = 3$. Then $x = 2(3) = 6$ and $y = 3(3) = 9$.",
        # A point not on a line is no system.
        "**Given**\n\nLine $2x + 3y = 7$, point $x = 1, y = 4$.\n\n**Steps**\n\nParallel line "
        "$2x + 3y = c$ gives $c = 2(1) + 3(4) = 14$.\n\n**Answer**\n\n$2x + 3y = 14$",
        # Solutions rounded to two places: 22/29 and -25/29.
        "**Steps**\n\n$7x + 5y = 1$\n$3x - 2y = 4$\n$x = 0.76, y = -0.86$",
    ],
)
def test_working_that_holds_gets_no_note(reply: str) -> None:
    """Review (#2520): each of these was noted as a slip."""
    assert working_note(reply) is None


def test_a_system_the_values_break_is_still_noted() -> None:
    """The live case (two batteries in parallel) still gets its note."""
    reply = (
        "**Steps**\n\n$8I_1 + 6I_2 = 10$\n$6I_1 + 10I_2 = 6$\n"
        "$I_1 = \\frac{15}{13}\\ A, I_2 = \\frac{1}{13}\\ A$"
    )
    assert working_note(reply) is not None


@pytest.mark.parametrize(
    "reply",
    [
        # Two roots, two circles and two parts reusing a name are other values (review, #2520).
        "**Steps**\n\n$x = \\frac{4+2}{2}$\n$x = \\frac{4-2}{2}$",
        "**Steps**\n\n$x = \\sqrt{9}$\n$x = \\sqrt{4}$",
        "**Steps**\n\n$A = \\pi (3)^2$\n$A = \\pi (5)^2$",
        "**(a)**\n\n$A = 3 \\times 4$\n\n**(b)**\n\n$A = 5 \\times 6$",
        "**(a)**\n\n$A = \\frac{1}{2} \\cdot 6 \\cdot 4$\n\n**(b)**\n\n$A = 5 \\times 5$",
    ],
)
def test_a_name_reused_for_another_value_is_no_slip(reply: str) -> None:
    assert working_note(reply) is None


def test_a_decimal_with_a_thousands_comma_is_never_rewritten() -> None:
    """Review (#2520): "1,224.74" was read as 1 and became "1225,224.74"."""
    reply = "So $\\sqrt{1500000}$ (approximately 1,224.74)."
    assert corrected_approximations(reply) == reply


@pytest.mark.parametrize(
    "reply", ["$\\pi \\approx \\frac{22}{7}$", "$\\sqrt{2} \\approx \\frac{7}{5}$"]
)
def test_an_exact_form_said_to_be_near_is_no_slip(reply: str) -> None:
    """Review (#2520): "pi ≈ 22/7" was held to 1e-6 and noted."""
    assert working_note("**Steps**\n\n" + reply) is None


@pytest.mark.parametrize(
    "reply",
    ["$\\frac{5000}{3} = 1670$", "$\\sqrt{2000000} \\approx 1410$", "$\\frac{7200}{3} = 2400$"],
)
def test_a_whole_number_rounded_to_its_tens_is_no_slip(reply: str) -> None:
    """Review (#2520): 1670 is 1666.67 to three figures."""
    assert working_note("**Steps**\n\n" + reply) is None
    assert corrected_approximations("So $\\frac{5000}{3}$ (approximately 1670).") == (
        "So $\\frac{5000}{3}$ (approximately 1670)."
    )


@pytest.mark.parametrize("exact", ["2^{10}", "1000\\sqrt{2}"])
def test_a_coarse_approximation_is_left_as_said(exact: str) -> None:
    """Review (#2520): "2^10 ≈ 1000" and "1000√2 ≈ 1400" round on purpose."""
    shown = "1000" if exact == "2^{10}" else "1400"
    reply = f"So ${exact}$ (approximately {shown})."
    assert corrected_approximations(reply) == reply
    assert working_note(f"**Steps**\n\n${exact} \\approx {shown}$") is None


def test_a_mixed_number_is_never_read_as_a_product() -> None:
    """Review (#2520): "1\\frac{1}{2}" was read as 1 * 1/2."""
    assert working_note("**Steps**\n\n$1\\frac{1}{2} \\times 4 = 6$") is None
    reply = "That is $1\\frac{1}{2}$ (approximately 1.5)."
    assert corrected_approximations(reply) == reply


def test_a_spaced_unknown_is_no_unit() -> None:
    """Review (#2520): "x = 7 - 2 y" read y as a unit, so x was 5 and the system "broke"."""
    reply = "**Steps**\n\n$x + y = 5$\n$x - y = 1$\n$x = 7 - 2 y$\n$y = 2$\n$x = 3$"
    assert working_note(reply) is None


@pytest.mark.parametrize(
    "reply",
    [
        "So $\\pi$ (approximately 22/7).",
        "So $\\frac{6}{8}$ (approximately 3/4).",
        "The odds are $\\frac{3}{1}$ (approximately 3:1).",
        "It takes $\\sqrt{6}$ hours (approximately 2-3 hours).",
        "It takes $\\sqrt{6}$ hours (approximately 2 to 3 hours).",
    ],
)
def test_a_fraction_ratio_or_range_is_never_rewritten(reply: str) -> None:
    """Review (#2520): "approximately 22/7" read 22 and became "3/7"."""
    assert corrected_approximations(reply) == reply


@pytest.mark.parametrize(
    ("reply", "school", "worked"),
    [
        # "**Answer:**" is a worked solution's heading only on a school question: a quiz's or a
        # recipe's answer is no worked card (review of #2604).
        ("**Answer:** It lasted about **6 years**.", False, False),
        ("**Answer:** You need **2 cups** of flour.", False, False),
        ("**Answer:** The height is approximately **2.03 mm**.", True, True),
        ("**Answer**\n\n$x = 3$", False, True),
    ],
)
def test_a_colon_answer_heading_is_worked_only_on_a_school_question(
    reply: str, school: bool, worked: bool
) -> None:
    assert is_worked_solution(reply, school=school) is worked


_TWO_ROOTS = (
    "$x = \\frac{-3+5}{4}$  \n$x = \\frac{2}{4}$  \n$x = \\frac{1}{2}$\n\n"
    "$x = \\frac{-3-5}{4}$  \n$x = \\frac{-8}{4}$  \n$x = -2$"
)


def test_a_root_worked_to_a_fraction_ends_its_chain() -> None:
    """A lesson's two roots worked one after the other: "x = 1/2" ended the first, and the
    second's "x = (-3-5)/4" was held to it, "Check this step: 1/2 = 0.50, not (-3-5)/4"
    (QA chat, 2026-12-12)."""
    assert working_note(_TWO_ROOTS) is None
    # A slip inside either root's working is still caught.
    assert working_note(_TWO_ROOTS.replace("\\frac{2}{4}", "\\frac{3}{4}")) is not None
    assert working_note(_TWO_ROOTS.replace("\\frac{-8}{4}", "\\frac{-6}{4}")) is not None


@pytest.mark.parametrize(
    ("text", "noted"),
    [
        ("$v = \\frac{45}{9}$  \n$v = 4$", True),
        ("$x = \\frac{-8}{4}$  \n$x = -3$", True),
        ("$t = 3.5/9.8$  \n$t = 0.38$", True),
        ("$v = \\frac{45}{9}$  \n$v = 5$", False),
        # A reduced fraction then a wrong decimal of it is still held.
        ("$t = \\frac{7}{8}$  \n$t = 0.785$", True),
        ("$x = \\frac{1}{2}$  \n$x = 0.6$", True),
    ],
)
def test_only_a_fraction_in_lowest_terms_ends_a_chain(text: str, noted: bool) -> None:
    """An unreduced fraction still has work left in it, so the next line is held to it
    (review of #3026)."""
    assert (working_note(text) is not None) is noted
