"""School homework helpers (complex, units, trig) — not geometry/calc I."""

from __future__ import annotations

import re

import pytest

from app.modules.math.ode import solve_ode
from app.modules.math.solve import discrete
from app.modules.math.solve import school_ops as math_school


def test_imaginary_unit_mapping_skips_sin_and_pi() -> None:
    assert math_school._imaginary_unit_to_sympy("3+4i") == "3+4I"
    assert math_school._imaginary_unit_to_sympy("3+4j") == "3+4I"
    assert math_school._imaginary_unit_to_sympy("2+3i*sin(30)") == "2+3I*sin(30)"
    assert math_school._imaginary_unit_to_sympy("sin(pi)+i") == "sin(pi)+I"


def test_evaluate_complex_plain() -> None:
    assert math_school.evaluate_complex("3+4i") == "3 + 4 i"
    assert math_school.evaluate_complex("3+4j") == "3 + 4 i"


def test_evaluate_complex_keeps_sin() -> None:
    """Regression: naive ``i``→``I`` replace turned ``sin`` into ``sIn``."""
    out = math_school.evaluate_complex("2+3i*sin(30)")
    assert "sIn" not in out
    assert r"\sin" in out
    assert "i" in out


def test_evaluate_complex_keeps_pi() -> None:
    out = math_school.evaluate_complex("2+3i*sin(pi/6)")
    assert "pI" not in out


def test_solve_ode_builds_eq_not_parse_string() -> None:
    out = solve_ode("dy/dx = y")
    assert out.solved
    low = out.latex.lower()
    assert "e" in low or "exp" in low


def test_solve_ode_yprime() -> None:
    out = solve_ode("y' = -2*y")
    assert out.solved
    assert "2" in out.latex or "e" in out.latex.lower()


def test_percent_change_and_percent_is() -> None:
    assert math_school.percent_increase(200, 12) == "224"
    assert math_school.percent_decrease(200, 12) == "176"
    assert math_school.percent_is(12, 50) == "24"


def test_sequence_ap_gp_and_mixed_refused() -> None:
    assert math_school.sequence_nth([3, 7, 11, 15], 10) == "39"
    assert math_school.sequence_sum([3, 7, 11, 15], 10) == "210"
    assert math_school.sequence_nth([2, 4, 8, 16], 5) == "32"
    assert math_school.sequence_sum([2, 4], 20) == "420"
    assert math_school.is_ap_or_gp([1, 2, 4, 7]) is False


def test_set_helpers() -> None:
    assert math_school.set_union([1, 2, 3], [3, 4]) == "{1, 2, 3, 4}"
    assert math_school.set_intersection([1, 2, 3], [3, 4]) == "{3}"
    assert math_school.set_difference([1, 2, 3], [3, 4]) == "{1, 2}"


def test_critical_points_cubic() -> None:
    out = math_school.critical_points("x**3 - 3*x")
    assert out.solved
    assert "1" in out.latex
    assert "-1" in out.latex


def test_formula_helpers():
    from app.modules.math import formulas as math_formulas

    assert math_formulas.percent_change_from(50, 80) == "60"
    assert math_formulas.round_decimal_places(3.14159, 3) == "3.142"
    assert math_formulas.infinite_geometric_sum([8, 4, 2]) == "16"
    assert math_formulas.line_through(1, 2, 3, 6) == "y = 2 x"
    assert math_formulas.vector_unit([3, 4]) == "<0.6, 0.8>"
    assert math_formulas.vector_angle_degrees([1, 0], [0, 1]) == r"90^\circ"
    assert math_formulas.complex_modulus("3+4i") == "5"
    assert math_formulas.geometric_pmf(2, 0.5) == "0.25"
    assert math_formulas.complement_probability(0.3) == "0.7"
    assert discrete.modular_inverse(3, 11) == "4"
    assert discrete.euler_totient(10) == "4"
    assert math_formulas.chinese_remainder(2, 3, 3, 5) == "8"
    assert math_formulas.sas_triangle_area(5, 6, 90) == "15"
    assert math_school.analyze_identity("sin(x)**2+cos(x)**2", "1")[0] is True
    assert math_school.analyze_identity("(x+1)**2", "x**2+2*x+1")[0] is True


@pytest.mark.parametrize(
    ("a", "b", "angle"),
    [
        ([1, 0], [0, 1], r"90^\circ"),
        ([1, 0], [1, 1], r"45^\circ"),
        ([1, 1, 1], [1, 0, 0], r"54.74^\circ"),
        # Not parallel, not perpendicular, not opposite: never shown as 0°, 90° or 180°.
        ([1, 0], [100000, 1], r"0.001^\circ"),
        ([1, 0], [-100000, 1], r"179.999^\circ"),
        ([1, 0], [1, 100000], r"89.999^\circ"),
    ],
)
def test_vector_angle_never_rounds_to_a_whole_angle_it_is_not(
    a: list[float], b: list[float], angle: str
) -> None:
    from app.modules.math import formulas as math_formulas

    assert math_formulas.vector_angle_degrees(a, b) == angle


@pytest.mark.parametrize(
    ("question", "op", "answer"),
    [
        # A decrease asked is answered by its size (maths round, 2026-12-18: -25).
        (
            "the value of a car fell from 18000 to 13500, find the percentage decrease",
            "percent_decrease_from",
            "25",
        ),
        ("percentage increase from 40 to 50", "percent_increase_from", "25"),
        # "Percent change" names no direction and keeps its sign.
        ("percentage change from 50 to 40", "percent_change_from", "-20"),
        # Both directions named: the signed change (review of #3134).
        (
            "what is the percentage increase or decrease from 50 to 40?",
            "percent_change_from",
            "-20",
        ),
        # The asked phrase wins over the story's verb.
        (
            "the price fell from 50 to 40, what is the signed percentage change?",
            "percent_change_from",
            "-20",
        ),
    ],
)
def test_a_percent_change_is_answered_in_the_direction_it_names(
    question: str, op: str, answer: str
) -> None:
    from app.core.config import get_settings
    from app.modules.math.tools.school.arithmetic import _verified_block_arithmetic
    from app.modules.math.tools.school.percentages import extract_percent_change_from

    intent = extract_percent_change_from(question, question.lower())
    assert intent is not None and intent.school_op == op
    block = _verified_block_arithmetic(intent, get_settings(), [])
    assert block is not None and block.text.endswith(f"Verified result: {answer}")
    # The working names the asked direction and comes to the same sign (review of #3134):
    # a decrease divides start - end, never end - start.
    working = next(line for line in block.text.splitlines() if line.startswith("Working:"))
    named = op.removeprefix("percent_").removesuffix("_from")
    assert f"\\text{{{named}}} = " in working
    shown = re.search(r"= \\frac\{(-?\d+)\}", working)
    assert shown is not None and (int(shown.group(1)) < 0) == answer.startswith("-")


def test_a_named_direction_its_numbers_contradict_is_declined() -> None:
    from app.modules.math.tools.school.percentages import extract_percent_change_from

    question = "the price rose from 50 to 40, what is the percentage increase?"
    assert extract_percent_change_from(question, question.lower()) is None


@pytest.mark.parametrize(
    "question",
    [
        "the temperature fell from -5 to -10, find the percentage decrease",
        "percentage increase from -10 to -5",
    ],
)
def test_a_change_of_a_negative_start_is_declined(question: str) -> None:
    from app.modules.math.tools.school.percentages import extract_percent_change_from

    assert extract_percent_change_from(question, question.lower()) is None
