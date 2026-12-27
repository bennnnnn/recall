"""An equation true for every value, or for none, gets its working and not only a verdict."""

import pytest

from app.core.config import Settings
from app.modules.math.schemas import EquationInput, MathIntent, SystemOfEquationsInput
from app.modules.math.solve import SolveServiceError, solve_equation, solve_system
from app.modules.math.solve.key_steps import equation_key_steps
from app.modules.math.solve.parse import parse_equation
from app.modules.math.sympy_tool import SympyAdapter
from app.modules.math.tools.block import _build_verified_block
from app.modules.math.tools.block.algebra import equation_answer
from app.modules.math.tools.extract import extract_math_intent
from app.tests.tool_context import tool_context


@pytest.mark.parametrize(
    ("lhs", "rhs", "variable", "steps"),
    [
        ("y+y", "2y", "y", [("Subtract", "2 y - 2 y"), ("True for every value of $y$", "0 = 0")]),
        ("x+1", "x", "x", [("Subtract", "x + 1 - x"), ("Never true, whatever $x$ is", "1 = 0")]),
        (
            "3(x-1)",
            "3x+4",
            "x",
            [
                ("Subtract", "3 x - 3 - 3 x"),
                ("Never true, whatever $x$ is", "-3 = 4"),
            ],
        ),
        (
            "(x+1)^2",
            "x^2+2x+1",
            "x",
            [
                ("Expand", "x^{2} + 2 x + 1 = x^{2} + 2 x + 1"),
                ("Subtract", "= x^{2} + 2 x + 1 - \\left(x^{2} + 2 x\\right)"),
                ("True for every value of $x$", "1 = 1"),
            ],
        ),
        (
            "(x+1)^2-x^2-2x",
            "1",
            "x",
            [("Expand", "1 = 1"), ("True for every value of $x$", "1 = 1")],
        ),
        # The constants agree only once simplified (review of #3257): never "Never true".
        (
            "x + sin(1)^2 + cos(1)^2",
            "x + 1",
            "x",
            [("Subtract", "- x"), ("True for every value of $x$", "= 1")],
        ),
        ("(x+1)^1000000", "(x+1)^1000000", "x", []),  # never multiplied out
        ("1/x", "1/x", "x", []),  # not every value: x = 0 is none
    ],
)
def test_the_unknown_leaves_both_sides(
    lhs: str, rhs: str, variable: str, steps: list[tuple[str, str]]
) -> None:
    _, left, right = parse_equation(EquationInput(lhs=lhs, rhs=rhs, variables=[variable]))
    written = equation_key_steps(left, right, variable)
    assert len(written) == len(steps)
    for step, (label, formula) in zip(written, steps, strict=True):
        assert step.label.startswith(label)
        assert formula in step.formula


def test_a_value_the_equation_leaves_out_is_not_called_true() -> None:
    """x/x + x = x + 1 is no equation at 0, which its card leaves out."""
    intent = extract_math_intent("Solve x/x + x = x + 1")
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and r"x \ne 0" in (block.canonical_answer or "")
    assert block.key_steps[-1].label == "True wherever both sides are defined"
    # What the model reads says the same.
    assert "True wherever both sides are defined" in block.text
    assert "every value" not in block.text and "all values" not in block.text


@pytest.mark.parametrize(
    "equation",
    [
        # True for some values only: neither "no solution" nor "all real numbers".
        "sqrt(x^2) = x",
        "ln(e^x) = x",
        "log(x^2) = 2log(x)",
        "log(x) = log(x)",
        "sqrt(x+1) = sqrt(x+1)",
        "(sqrt(x))^2 = x",
        "e^(ln(x)) = x",
        # Review of #3262: true from 10 on, past every value first tried; and inside a stretch.
        "sqrt((x-10)^2) = x-10",
        "sqrt((x-1000)^2) = x-1000",
        "|x-3| + |x-5| = 2",
        "sqrt((x-3)^2) + sqrt((x-5)^2) = 2",
        "||x|-3| = 3-|x|",
        "sqrt(x^2) + x = 0",
        "(x-1)*ln(e^x) = (x-1)*x",
    ],
)
@pytest.mark.parametrize("ask", ["", "Solve "])
def test_a_verdict_nothing_proves_is_not_given(ask: str, equation: str) -> None:
    """Late review of #3257, 2026-12-26."""
    intent = extract_math_intent(ask + equation)
    block = intent and _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert not block or "no solution" not in (block.canonical_answer or "")
    assert not block or "all real numbers" not in (block.canonical_answer or "")
    assert not block or not block.canonical_answer  # nor one of its values, as if the only one


@pytest.mark.parametrize(
    "equation",
    [
        "sqrt(x) = -1",
        "2^x = 0",
        "1/x = 0",
        "x^2/x = 0",
        "|x| = -2",
        "x + 1 = x",
        "sin(x) = 2",
        "e^(100x) = 0",
        "|x-3| + |x-5| = 1",
    ],
)
def test_a_contradiction_keeps_its_verdict(equation: str) -> None:
    intent = extract_math_intent(f"Solve {equation}")
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and "no" in (block.canonical_answer or "")


@pytest.mark.parametrize(("equation", "law"), [("x^0.5 = 0", False), ("x^0 + x = 3", True)])
def test_only_a_whole_zero_power_brings_its_law(equation: str, law: bool) -> None:
    """Review of #3262: the 0 of ``x^0.5`` was read as the whole power."""
    intent = extract_math_intent(f"Solve {equation}")
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None
    assert any("zero-exponent" in step.label for step in block.key_steps) is law


@pytest.mark.parametrize("equation", ["sqrt(x^2) = |x|", "sqrt(x^2+1) = sqrt(x^2+1)"])
def test_a_root_that_leaves_no_value_out_keeps_its_verdict(equation: str) -> None:
    """Review of #3262: true for every real value, and left with no answer."""
    intent = extract_math_intent(f"Solve {equation}")
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and "all real numbers" in (block.canonical_answer or "")


def test_a_root_that_leaves_one_value_out_has_no_verdict() -> None:
    """``log(x^2)`` is undefined at 0 alone."""
    with pytest.raises(SolveServiceError):
        solve_equation(EquationInput(lhs="log(x^2)", rhs="log(x^2)", variables=["x"]))


async def test_the_tool_leaves_out_the_value_the_card_does() -> None:
    """Review of #3262: "true wherever both sides are defined", then "all real numbers"."""
    result = await SympyAdapter(Settings(math_tools_enabled=True)).invoke(
        {"action": "solve", "lhs": "x/x + x", "rhs": "x + 1", "variables": ["x"]}, tool_context()
    )
    assert r"x \ne 0" in result.content and "all real numbers" not in result.content


def test_a_root_that_holds_over_a_stretch_is_not_the_only_one() -> None:
    """Review of #3262: x = -1 alone, though every x >= 0 is a solution too."""
    with pytest.raises(SolveServiceError):
        solve_equation(EquationInput(lhs="(x+1)*sqrt(x^2)", rhs="(x+1)*x", variables=["x"]))


def test_a_logarithm_of_another_letter_too_has_no_verdict() -> None:
    """Review of #3262: ``ln(x + a)`` needs x > -a, and got "all real numbers"."""
    with pytest.raises(SolveServiceError):
        solve_equation(EquationInput(lhs="ln(x+a)", rhs="ln(x+a)", variables=["x"]))


def test_a_lone_root_at_a_value_tried_keeps_its_answer() -> None:
    """Review of #3262: 53/97 is where a stretch is tried."""
    result = solve_equation(EquationInput(lhs="abs(x)", rhs="53/97", variables=["x"]))
    assert result.solution_kind == "finite" and len(result.solutions_latex) == 2


@pytest.mark.parametrize(
    ("equation", "answer"),
    [
        ("(x-1)^0 + x = 2", "no solution"),
        ("(x-1)^0 + x = 5", "x = 4"),
        ("(x-1)^0 = 1", r"x \ne 1"),
        ("5x^0 + x = 5", "no solution"),
        ("x**0 + x = 1", "no solution"),
        ("x^0 + x = 1", "no solution"),
        ("x^0 = 1", r"x \ne 0"),
        ("x^0 + x = 3", "x = 2"),
    ],
)
def test_a_zero_power_leaves_zero_out_of_the_answer(equation: str, answer: str) -> None:
    """Review of #3262: the working said x is not 0, and the card x = 0."""
    intent = extract_math_intent(f"Solve {equation}")
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and answer in (block.canonical_answer or "")


def test_a_system_with_an_equation_true_over_a_stretch_has_no_verdict() -> None:
    """Review of #3262: "no solution", though x = 1, y = 2 is one."""
    system = SystemOfEquationsInput(
        equations=[("sqrt(x^2)", "x"), ("y", "2")], variables=["x", "y"]
    )
    with pytest.raises(SolveServiceError):
        solve_system(system)


def test_a_system_that_contradicts_itself_keeps_its_verdict() -> None:
    system = SystemOfEquationsInput(equations=[("x+y", "1"), ("x+y", "2")], variables=["x", "y"])
    assert solve_system(system).solution_kind == "none"


@pytest.mark.parametrize(
    ("lhs", "rhs"),
    [
        ("sqrt(1/((x-10)^2-1))", "sqrt(1/((x-10)^2-1))"),  # not real between 9 and 11
        ("x^0 + sin(x)", "1"),  # every n*pi but 0
        ("a*x", "a*x + a"),  # every x when a = 0
        ("(x+1)*sqrt(x^2) + ln(x)", "(x+1)*x + ln(x)"),  # every x > 0
    ],
)
def test_an_unproven_verdict_is_not_given(lhs: str, rhs: str) -> None:
    """Second review of #3262."""
    with pytest.raises(SolveServiceError):
        solve_equation(EquationInput(lhs=lhs, rhs=rhs, variables=["x"]))


@pytest.mark.parametrize("equation", ["sin(x)/cos(x) = 1", "sin(x) = 1/2"])
def test_a_trig_equation_keeps_its_answer(equation: str) -> None:
    lhs, rhs = equation.split(" = ")
    assert solve_equation(EquationInput(lhs=lhs, rhs=rhs, variables=["x"])).solutions_latex


def test_a_decimal_is_given_only_for_a_root_of_the_answer() -> None:
    """Second review of #3262: "no solution", then x is about 0."""
    for equation, shown in (("x^0 + x = 1", False), ("x^2 = 2", True)):
        intent = extract_math_intent(f"Solve {equation}")
        assert intent is not None
        intent = intent.model_copy(update={"school_op": "exact_and_decimal"})
        block = _build_verified_block(intent, Settings(math_tools_enabled=True))
        assert block is not None
        assert (r"\approx" in (block.direct_reply or "")) is shown


def test_a_left_out_root_is_no_contradiction() -> None:
    """Third review of #3262."""
    steps = solve_equation(EquationInput(lhs="x^0 + x", rhs="1", variables=["x"])).steps
    assert "contradiction" not in steps[-1] and steps[-1].startswith("No solution")


def test_a_zero_power_of_a_sine_has_no_verdict() -> None:
    """Review of #3262: every multiple of pi is left out, and two were named."""
    with pytest.raises(SolveServiceError):
        solve_equation(EquationInput(lhs="sin(x)^0", rhs="1", variables=["x"]))


@pytest.mark.parametrize(
    ("lhs", "rhs"),
    [("sin(x)/cos(x)", "tan(x)"), ("tan(x)*cos(x)", "sin(x)"), ("sin(x)/sin(x)", "1")],
)
def test_a_trig_identity_with_gaps_is_not_true_for_every_value(lhs: str, rhs: str) -> None:
    """Review of #3262: each was "all real numbers", or all but two of the endless gaps."""
    with pytest.raises(SolveServiceError):
        solve_equation(EquationInput(lhs=lhs, rhs=rhs, variables=["x"]))


def test_a_tangent_of_a_number_leaves_nothing_out() -> None:
    result = solve_equation(EquationInput(lhs="x+tan(1)", rhs="tan(1)+x", variables=["x"]))
    assert result.solution_kind == "infinite"


def test_both_roots_of_an_odd_root_get_their_decimal() -> None:
    """Review of #3262: the answer was both, the decimals the positive one alone."""
    text = "Solve x^(2/3) = 2. Give an exact answer and decimal approximation."
    intent = extract_math_intent(text)
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and block.direct_reply is not None
    assert "-2.82843" in block.direct_reply and r"\approx 2.82843" in block.direct_reply


def test_the_working_of_a_zero_power_names_its_base_and_checks_no_left_out_root() -> None:
    """Review of #3262: the hint said x is not 0 of ``(x-1)^0``, and 0 was put into ``x^0``."""
    for equation, law in (
        ("(x-1)^0 + x = 1", r"\left(x - 1\right)^0 = 1 for x - 1 \ne 0"),
        ("x^0 + x = 1", r"x^0 = 1 for x \ne 0"),
    ):
        intent = extract_math_intent(f"Solve {equation}")
        assert intent is not None
        block = _build_verified_block(intent, Settings(math_tools_enabled=True))
        assert block is not None and law in block.text
        assert not (block.check_latex and equation.startswith("x^0"))


@pytest.mark.parametrize(
    ("equation", "ending"),
    [
        ("x^0 + x^2 = 1", r"\text{no solution}"),
        ("x^0 + x^2 = x + 1", "x = 1"),
        ("x^0 + x = 3", None),
        ("x^0 = 2", None),
        ("x^0 = 1", None),
        ("x^3/x = 0", r"\text{no solution}"),
    ],
)
def test_the_working_ends_without_the_root_left_out(equation: str, ending: str | None) -> None:
    """Review of #3262: it ended on ``x = 0`` under an answer of no solution."""
    intent = extract_math_intent(f"Solve {equation}")
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and block.key_steps
    last = block.key_steps[-1]
    rejected = last.formula if last.label == "Reject excluded values" else None
    assert rejected == ending


def test_a_zero_power_is_not_counted_as_a_denominator() -> None:
    """Third review of #3262: "a denominator cannot be zero", of an equation with none."""
    intent = extract_math_intent("How many solutions does x^0 + x^2 = 1 have?")
    block = intent and _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert not block or "denominator" not in f"{block.direct_reply} {block.worked_reply}"


@pytest.mark.parametrize("equation", ["(x-2)/(x-2) + x = 3", "x^2/x = 0"])
def test_a_root_left_out_is_never_checked_as_true(equation: str) -> None:
    """Review of #3262: "3 = 3 (true)" stood under "no solution, x is not 2"."""
    intent = extract_math_intent(f"Solve {equation}")
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert (
        block is not None and "no solution" in str(block.canonical_answer) and not block.check_latex
    )


def test_a_half_written_as_a_decimal_is_a_root() -> None:
    """Review of #3262: every x >= 0 holds too, and x = -1 alone was certified."""
    with pytest.raises(SolveServiceError):
        solve_equation(EquationInput(lhs="(x+1)*(x^2)^0.5", rhs="(x+1)*x", variables=["x"]))


def test_a_system_that_turns_on_another_letter_gets_no_verdict() -> None:
    """Review of #3262: a = 0 makes it true for every x."""
    with pytest.raises(SolveServiceError):
        solve_system(
            SystemOfEquationsInput(equations=[("a*x", "a*x + a"), ("y", "2")], variables=["x", "y"])
        )


def test_a_root_solve_misses_is_not_no_solution() -> None:
    """Review of #3262: x = 0 makes it true."""
    with pytest.raises(SolveServiceError):
        solve_equation(EquationInput(lhs="sqrt(x^5 - 3x + 1)", rhs="1", variables=["x"]))


def test_a_root_that_can_never_be_negative_has_no_solution() -> None:
    result = solve_equation(EquationInput(lhs="sqrt(x)", rhs="-2", variables=["x"]))
    assert result.solution_kind == "none"


@pytest.mark.parametrize(
    ("lhs", "rhs"),
    [
        ("tan(x)*cos(x)", "1"),
        ("tan(2*x)*cos(2*x)", "1"),
        ("tan(x^2)*cos(x^2)", "1"),
        ("ln(sin(x))", "ln(sin(x))"),
        ("sqrt(x^5 - x)", "0"),
        ("ln(x^5 - x + 1)", "0"),
        ("sqrt(x^3 + 30x^2 + 297x + 971)", "sqrt(x^3 + 30x^2 + 297x + 971)"),
    ],
)
def test_an_equation_it_cannot_prove_gets_no_verdict(lhs: str, rhs: str) -> None:
    """Review of #3262: ``tan(x)cos(x) = 1`` holds only where tan(x) is undefined."""
    with pytest.raises(SolveServiceError):
        solve_equation(EquationInput(lhs=lhs, rhs=rhs, variables=["x"]))


def test_tan_alone_is_still_solved() -> None:
    assert solve_equation(EquationInput(lhs="tan(x)", rhs="1", variables=["x"])).solutions_latex


def test_theta_is_drawn_as_its_letter() -> None:
    data = EquationInput(lhs="1/theta", rhs="2", variables=["theta"])
    assert equation_answer(solve_equation(data), "theta") == r"\theta = \frac{1}{2}"


@pytest.mark.parametrize(
    "equations",
    [[("sqrt(x^2)", "x + y"), ("y", "0")], [("sqrt(x^5 - 3x + 1)", "1"), ("y", "2")]],
)
def test_a_system_it_cannot_prove_gets_no_verdict(equations: list[tuple[str, str]]) -> None:
    with pytest.raises(SolveServiceError):
        solve_system(SystemOfEquationsInput(equations=equations, variables=["x", "y"]))


def test_a_sine_keeps_its_decimal_answers() -> None:
    intent = MathIntent(
        kind="equation",
        operation="solve",
        school_op="exact_and_decimal",
        lhs="sin(x)",
        rhs="1/2",
        variable="x",
    )
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and "0.523599" in (block.direct_reply or "")


def test_a_zero_power_still_checks_its_root() -> None:
    intent = extract_math_intent("Solve x^0 + x = 3")
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and block.check_latex


def test_a_rejected_root_gets_no_decimal() -> None:
    """Review of #3262: ln(x - 1) has no value at -2, which stood beside the right x = 3."""
    text = "Solve ln(x-1) = ln(x^2-7). Give an exact answer and decimal approximation."
    intent = extract_math_intent(text)
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and block.direct_reply is not None
    assert r"\approx 3" in block.direct_reply and r"\approx -2" not in block.direct_reply


def test_a_real_answer_gets_no_imaginary_decimal() -> None:
    intent = extract_math_intent("Solve x^4 = 16. Give an exact answer and decimal approximation.")
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and block.direct_reply is not None
    assert r"x \approx -2.0 \text{ or } x \approx 2.0$" in block.direct_reply
    assert block.direct_reply.count(r"\approx") == 2


def test_all_the_roots_asked_for_get_their_decimals() -> None:
    text = "Solve x^4 = 16. Find all roots. Give an exact answer and decimal approximation."
    intent = extract_math_intent(text)
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and (block.direct_reply or "").count(r"\approx") == 4
