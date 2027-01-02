"""Equations stacked on the math keyboard, sent to the chat."""

import pytest

from app.modules.math.schemas import SystemOfEquationsInput
from app.modules.math.solve.systems import solve_system
from app.modules.math.tools.extract import extract_math_intent, is_declined
from app.modules.math.tools.keyboard_notation import keyboard_math_to_plain
from app.services.solving import SolveServiceError


def _stacked(*rows: str) -> str:
    return r"$\begin{cases}" + r"\\".join(rows) + r"\end{cases}$"


@pytest.mark.parametrize(
    "ask", ["", "solve ", "solve for x and y ", "find x and y\n", "(2) ", "2) ", "(a) ", "1. "]
)
@pytest.mark.parametrize(
    "rows",
    [("{x+y=5}", "{x-y=1}"), ("x+y=5", "x-y=1"), (r"{\frac{x}{2}+y=4}", "{x-y=1}", "{z=2}")],
)
def test_a_stacked_system_is_read_as_a_system(ask, rows):
    intent = extract_math_intent(ask + _stacked(*rows))
    assert intent is not None
    assert intent.kind == "system"
    assert len(intent.system_equations) == len(rows)


def test_a_closing_equals_asks_for_the_same_values():
    asked = keyboard_math_to_plain(_stacked("{x+y=5}", "{x-y=1}")[:-1] + "=$")
    assert asked == keyboard_math_to_plain(_stacked("{x+y=5}", "{x-y=1}"))


@pytest.mark.parametrize(
    "after",
    [
        " x=? y=?",
        " x and y",
        " y",
        " find x and y",
        ".",
        "\nthanks",
        " I need to graph this",
        " i have to graph them",
    ],
)
def test_words_after_a_system_are_no_part_of_its_last_row(after):
    intent = extract_math_intent(_stacked("{x+y=5}", "{x-y=1}") + after)
    if intent is not None and not is_declined(intent):
        assert intent.system_equations == [("x+y", "5"), ("x-y", "1")]


def test_words_after_two_curves_are_no_part_of_the_last():
    intent = extract_math_intent("graph " + _stacked("{y=x}", "{y=2}") + " x from 0 to 4")
    assert intent is None or intent.kind != "graph_pair" or intent.expr2 == "2"


@pytest.mark.parametrize(
    ("pairs", "kind", "count"),
    [
        ([("y", "x^2+1"), ("y", "0")], "none_real", 0),
        ([("x^2+y^2", "1"), ("x+y", "5")], "none_real", 0),
        ([("y", "x^3-1"), ("y", "0")], "finite", 1),
        ([("x^2+y^2", "5"), ("x+y", "3")], "finite", 2),
        ([("x+y", "5"), ("x+y", "6")], "none", 0),
    ],
)
def test_a_system_is_solved_over_the_reals(pairs, kind, count):
    found = solve_system(SystemOfEquationsInput(equations=pairs, variables=["x", "y"]))
    assert (found.solution_kind, len(found.solutions)) == (kind, count)


@pytest.mark.parametrize("between", ["\n", " ", " and ", ", "])
def test_two_systems_are_not_solved_as_one(between):
    two = _stacked("{x+2y=4}", "{3x-y=5}") + between + _stacked("{a+b=2}", "{a-b=0}")
    assert is_declined(extract_math_intent(two))


@pytest.mark.parametrize(
    "rows",
    [
        ("{x+y=5}", "{x-y=1}", "{}"),
        ("{x+y=5}", "{}"),
        ("{2x+y=7}", "{x-y=}"),
        ("{x+1=2}", "{2x=6}"),
    ],
)
def test_a_system_not_read_row_for_row_is_not_answered(rows):
    assert is_declined(extract_math_intent("solve " + _stacked(*rows)))


@pytest.mark.parametrize("cancelled", ["x/x+y", "(x-y)/(x-y)+y", "x**(-1)*x+y"])
def test_a_solution_the_equations_have_no_value_at_is_refused(cancelled):
    whole = SystemOfEquationsInput(equations=[("x/2+y", "4"), ("1/x", "1/2")], variables=["x", "y"])
    assert solve_system(whole).solutions == [{"x": "2", "y": "3"}]
    pairs = [(cancelled, "1"), ("x-y", "0")]
    with pytest.raises(SolveServiceError):
        solve_system(SystemOfEquationsInput(equations=pairs, variables=["x", "y"]))


def test_a_function_in_pieces_is_no_system():
    pieces = _stacked("x & x>0", "-x & x<0")
    assert keyboard_math_to_plain(pieces).count(",") == 0


def test_an_ampersand_in_the_words_hides_no_lost_row():
    text = "Solve $\\begin{cases}{x+1=2}\\\\{2x=6}\\end{cases}$ & show steps"
    assert is_declined(extract_math_intent(text))


def test_a_family_of_solutions_that_a_row_divides_by_is_refused():
    pairs = [("x/y", "1"), ("x-y", "0")]
    with pytest.raises(SolveServiceError):
        solve_system(SystemOfEquationsInput(equations=pairs, variables=["x", "y"]))
    halves = [("x/2+y/2", "1"), ("x+y", "2")]
    kept = solve_system(SystemOfEquationsInput(equations=halves, variables=["x", "y"]))
    assert kept.solution_kind == "infinite"


def test_stacked_curves_are_graphed_when_a_graph_is_asked():
    intent = extract_math_intent("graph " + _stacked("{y=2x+1}", "{y=-x+4}"))
    assert intent is not None and intent.kind == "graph_pair"
    assert (intent.expr, intent.expr2) == ("2x+1", "-x+4")


def test_curves_no_graph_reads_whole_are_left_to_the_model():
    for rows in (("{y=x}", "{y=2x}", "{y=3x}"), ("{x+y=5}", "{x-y=1}")):
        intent = extract_math_intent("graph " + _stacked(*rows))
        assert intent is None or intent.kind not in {"graph", "graph_pair", "system"}


@pytest.mark.parametrize(
    "text",
    [
        _stacked("{x+y=50\\%}", "{x-y=0}"),
        "x+y=50%, x-y=0",
        "$x+1=50\\%$",
        "solve x + 1 = 50 %",
        "solve x > 50%",
    ],
)
def test_an_equation_closing_on_a_percent_is_not_solved_without_it(text):
    """``x+y=50%`` over ``x-y=0`` was answered 25 each, not a quarter (review of #3284)."""
    assert extract_math_intent(text) is None


def test_a_percent_beside_the_equation_hides_nothing():
    intent = extract_math_intent("solve 2x+3=11, I got 50% wrong last time")
    assert intent is not None and intent.kind == "equation"


@pytest.mark.parametrize("side", ["(sqrt(a))^2", "a^2/a", "e^(ln(a))"])
def test_a_side_true_only_for_some_values_of_a_letter_is_refused(side):
    """``x + y = (sqrt(a))^2`` is a only where a is not below 0 (review of #3284)."""
    pairs = [("x+y", side), ("x-y", "1")]
    with pytest.raises(SolveServiceError):
        solve_system(SystemOfEquationsInput(equations=pairs, variables=["x", "y"]))
    pairs[0] = ("x+y", "2*a")
    assert solve_system(SystemOfEquationsInput(equations=pairs, variables=["x", "y"])).solutions


def test_a_family_that_is_not_real_everywhere_is_refused():
    circle_of_none = [("x**2+y**2", "0"), ("2*x**2+2*y**2", "0")]
    with pytest.raises(SolveServiceError):
        solve_system(SystemOfEquationsInput(equations=circle_of_none, variables=["x", "y"]))


@pytest.mark.parametrize(
    ("ask", "real"),
    [
        ("Find all complex solutions: ", False),
        ("If no real solution exists, give the complex ones: ", False),
        ("Find all solutions: ", True),
        # Named to leave them out (review of #3284).
        ("Do not include complex solutions: ", True),
        ("Find the real solutions only, not the imaginary ones: ", True),
        ("Find only real solutions, I know the complex ones: ", True),
    ],
)
def test_complex_solutions_are_given_when_asked_for(ask, real):
    from app.core.config import Settings
    from app.modules.math.tools.block.algebra import _verified_block_system

    intent = extract_math_intent(f"{ask}x^2+y^2=1, x+y=5")
    assert intent is not None
    block = _verified_block_system(intent, Settings(), [])
    assert block is not None and ("no real solution" in str(block.canonical_answer)) is real


@pytest.mark.parametrize(
    ("rows", "answer"),
    [
        # Neither root is real at 2 (review of #3284).
        (("{\\sqrt{x-3}=\\sqrt{1-x}}", "{y=x}"), r"\text{no real solution}"),
        # 0.5 is a square root as 1/2 is (review of #3284).
        (("{(x^{0.5})^{2}+y=-2}", "{x-y=0}"), r"\text{no real solution}"),
        (("{(x^{0.25})^{4}+y=-2}", "{x-y=0}"), r"\text{no real solution}"),
        (("{(x^{0.5})^{2}+y=8}", "{x-y=0}"), "x = 4, y = 4"),
        (("{0.1x+0.2y=0.3}", "{x-y=1}"), r"x = \frac{5}{3}, y = \frac{2}{3}"),
        # A power pasted as one character (review of #3284).
        (("{x\u00b2+y\u00b2=5}", "{x-y=1}"), "x = -1, y = -2; x = 2, y = 1"),
        # y can be anything.
        (("{x=0}", "{xy=0}"), r"\text{infinitely many solutions},\quad x = 0"),
        (
            ("{x+y+z=6}", "{2x+2y+2z=12}", "{3x+3y+3z=18}"),
            r"\text{infinitely many solutions},\quad x = - y - z + 6",
        ),
    ],
)
def test_send_says_what_the_calculator_page_says(rows, answer):
    from app.core.config import Settings
    from app.modules.math.tools.block.algebra import _verified_block_system

    intent = extract_math_intent(_stacked(*rows))
    assert intent is not None
    block = _verified_block_system(intent, Settings(), [])
    assert block is not None and block.canonical_answer == answer


@pytest.mark.parametrize(
    "text",
    [
        "If 0.75x = 30 after 25% off, find x",
        "solve 0.8x = 40 after a 20% discount",
        "Solve 3x - 7 = 11. This is 20% of my homework",
        "At a 25%-off sale, solve 0.75x = 30",
        "At 20% a year, solve 1.2x = 60",
        "Q3 [10%] Solve 2x + 3 = 11",
        "Solve 1.2x = 60, up 20% by June",
        "Solve 1.2x = 60, 20% más caro",
        "Solve 1.2x = 60, 20% água",
        "Solve 1.05^t = 2 at 5%/yr",
        "Solve 1.03^n = 2 at 3% p.a.",
        "The tax is 20%. Solve 1.2x = 60",
        "With 15% (tax) added, solve 1.15x = 23",
    ],
)
def test_a_percent_of_something_else_leaves_the_equation_answered(text):
    intent = extract_math_intent(text)
    assert intent is not None and intent.kind == "equation"


@pytest.mark.parametrize(
    "text",
    [
        "x+y=50%, x-y=10%",
        r"Solve $x=\frac{1}{2}+50\%$",
        r"$2x = 5 \cdot 50\%$",
        "solve 20% = 2x",
        "50%xy+x=1, x-y=0",
        "50% xy+x=1, x-y=0",
        "x + 50%-xy = 1, x-y=0",
        "50%mn+n=1, m-n=0",
        "0.5x = 50%",
        r"$\begin{cases}{50\%+x+y=1}\\{x-y=0}\end{cases}$",
        "solve 50% + x = 1",
        "solve (50%) + x = 1",
        r"$\begin{cases}{50\%x+y=1}\\{x-y=0}\end{cases}$",
        r"$\begin{cases}{x+50\%y=1}\\{x-y=0}\end{cases}$",
        r"$\begin{cases}{50\%(x+1)=1}\\{x-y=0}\end{cases}$",
        "solve (20%)x = 5",
        "20% of 50 + x = 30",
    ],
)
def test_a_percent_that_ends_a_side_is_not_left_out(text):
    from app.modules.math.schemas.intent import is_declined

    intent = extract_math_intent(text)
    assert intent is None or is_declined(intent)


@pytest.mark.parametrize(
    "rows",
    [
        (r"{\sqrt{x}+y=\sqrt{x}+2}", "{2y=4}"),  # true for x >= 0 alone (review of #3284)
        (r"{\ln(x)+y=\ln(x)+2}", "{2y=4}"),
        (r"{\sqrt{x}=\sqrt{x}}", "{y=y}"),
        ("{asin(x)+y=asin(x)+1}", "{x=2}"),  # no inverse sine of 2
        ("{acosh(x)+y=acosh(x)+1}", "{x=0}"),
    ],
)
def test_a_system_true_for_part_of_the_numbers_is_not_answered(rows):
    from app.core.config import Settings
    from app.modules.math.tools.block import verified_block

    intent = extract_math_intent(_stacked(*rows))
    assert intent is None or verified_block(intent, Settings()) is None


@pytest.mark.parametrize(
    ("rows", "answer", "last"),
    [
        (("{1.5x+2y=8}", "{x-y=0}"), r"x = \frac{16}{7}, y = \frac{16}{7}", r"= \frac{16}{7}"),
        (("{x+y=20}", "{0.05x+0.1y=1.25}"), "x = 15, y = 5", "= 15"),
        (("{0.5x+y=2.25}", "{x-y=0}"), "x = 1.5, y = 1.5", "= 1.5"),
        # One value ends as a decimal and one does not, or only the working's do not.
        (("{x+3y=1}", "{0.3x-1.5y=0.7}"), r"x = 1.5, y = - \frac{1}{6}", "= 1.5"),
        (("{-x+5y=-1.2}", "{-2x+9y=0.6}"), "x = -13.8, y = -3", "= -13.8"),
        (("{6x+1.5y=-2.3}", "{-3x-y=6}"), r"x = \frac{67}{15}, y = -19.4", "= -19.4"),
        (("{0.3x+0.3y=10}", "{3x-y=3}"), r"x = \frac{109}{12}, y = 24.25", "= 24.25"),
    ],
)
def test_the_working_ends_on_the_cards_numbers(rows, answer, last):
    from app.core.config import Settings
    from app.modules.math.tools.block import verified_block

    intent = extract_math_intent(_stacked(*rows))
    assert intent is not None
    block = verified_block(intent, Settings())
    assert block is not None and block.canonical_answer == answer
    assert block.key_steps and block.key_steps[-1].formula.endswith(last)
    assert ".0" not in (block.check_latex or "").replace(".05", "")


@pytest.mark.parametrize(
    ("rows", "check"),
    [
        (
            ("{0.2x+0.3y=1.3}", "{x-y=0.5}"),
            r"0.2 \left(2.9\right) + 0.3 \left(2.4\right) = 1.3"
            "\n"
            r"\left(2.9\right) - \left(2.4\right) = 0.5",
        ),
        (
            ("{1.5x+2y=8}", "{x-y=0}"),
            r"1.5 \left(\frac{16}{7}\right) + 2 \left(\frac{16}{7}\right) = 8"
            "\n"
            r"\left(\frac{16}{7}\right) - \left(\frac{16}{7}\right) = 0",
        ),
    ],
)
def test_the_check_is_the_typed_equations_at_the_cards_numbers(rows, check):
    from app.core.config import Settings
    from app.modules.math.tools.block import verified_block

    intent = extract_math_intent(_stacked(*rows))
    assert intent is not None
    block = verified_block(intent, Settings())
    assert block is not None and block.check_latex == check


@pytest.mark.parametrize(
    "rows",
    [
        ("{x:y=2:3}", "{x+y=5}"),
        ("{x+y=5}", "{x:y=2:3}"),
        (r"{\alpha +x+y=5}", "{x-y=1}"),
        (r"{x-y=1}", r"{\varphi +x+y=5}"),
        ("{\u03b1+x+y=5}", "{x-y=1}"),
    ],
)
def test_a_row_read_in_part_is_not_solved(rows):
    from app.modules.math.schemas.intent import is_declined

    intent = extract_math_intent(_stacked(*rows))
    assert intent is None or is_declined(intent) or not intent.system_equations


@pytest.mark.parametrize(
    "rows",
    [
        (r"{1\frac{1}{2}x+y=4}", "{x-y=1}"),
        (r"{\sqrt[3]{x}+y=3}", "{y=1}"),
        (r"{2\cdot x+\pi y=3}", "{x-y=0}"),
        (r"{\left|x\right|+y=3}", "{y=1}"),
    ],
)
def test_a_row_read_whole_in_other_signs_is_a_system(rows):
    intent = extract_math_intent(_stacked(*rows))
    assert (
        intent is not None and intent.kind == "system" and len(intent.system_equations or ()) == 2
    )
