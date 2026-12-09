"""The option of a practice card that says a verified antiderivative in a form of its own
(``math.card_options``), and a balance's coefficients (``chemistry.card_options``)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.chemistry.card_options import option_holding as coefficients_holding
from app.modules.math.card_form import read_tex
from app.modules.math.card_options import option_holding, option_workings
from app.services.solving import SEVERAL_HOLD, VerifiedMathBlock

_PARTS = (
    "$-x \\sin x + \\cos x + C$",
    "$x \\sin x + \\cos x + C$",
    "$x \\sin x - \\cos x + C$",
    "$x \\cos x - \\sin x + C$",
)


def _block(answer: str, *, antiderivative: bool = False) -> VerifiedMathBlock:
    return VerifiedMathBlock(text="", canonical_answer=answer, antiderivative=antiderivative)


@pytest.mark.parametrize(
    ("answer", "options", "antiderivative", "expected"),
    [
        # kebede#140: SymPy's own spelling against the card's.
        ("x \\sin{\\left(x \\right)} + \\cos{\\left(x \\right)} + C", _PARTS, True, 1),
        # An antiderivative shifted by a constant is the same one.
        ("\\frac{x^{2}}{2} + C", ("$x^2 + C$", "$\\frac{x^2 + 1}{2} + C$", "$2x + C$"), True, 1),
        # A thin space in an option is spacing, not a list.
        (
            "x \\sin{\\left(x \\right)} + \\cos{\\left(x \\right)} + C",
            ("$x\\,\\sin x + \\cos x + C$", *_PARTS[2:]),
            True,
            0,
        ),
        # Any other card's form is its answer: an option equal in value but written otherwise
        # answers "Expand", "Factor" or "Simplify" not at all (review of #2877).
        (
            "x^{2} + 2 x + 1",
            ("$(x+1)(x+1)$", "$x^2+1$", "$x^2+2x$", "$x^2+x+1$"),
            False,
            None,
        ),
        (
            "6 x \\sin{\\left(x \\right)} + 3 x^{2} \\cos{\\left(x \\right)}",
            ("$6x \\cos x$", "$6x \\sin x + 3x^2 \\cos x$", "$3x^2 \\cos x$"),
            False,
            None,
        ),
        # An option in words: no verdict.
        (
            "x \\sin{\\left(x \\right)} + \\cos{\\left(x \\right)} + C",
            (*_PARTS[:3], "None of these"),
            True,
            None,
        ),
        # No option equal: no verdict (that none is right is never said from a reading).
        ("x \\sin{\\left(x \\right)} + C", _PARTS, True, None),
        # A plain number is a value: ``quiz_values`` compares it.
        ("6", ("$6$", "$0$", "$9$"), False, None),
        # An option with no constant is no antiderivative: no verdict.
        ("\\frac{x^{2}}{2} + C", ("$\\frac{x^2}{2}$", "$x^2 + C$"), True, None),
    ],
)
def test_the_one_option_equal_to_the_answer(
    answer: str, options: tuple[str, ...], antiderivative: bool, expected: int | None
) -> None:
    block = _block(answer, antiderivative=antiderivative)
    assert option_holding(block, options) == expected


def _balance(answer: str, op: str = "balance", target: str | None = None) -> Any:
    intent = SimpleNamespace(chemistry_op=op, target=target)
    return SimpleNamespace(canonical_answer=answer, intent=intent)


@pytest.mark.parametrize(
    ("block", "options", "expected"),
    [
        # kebede#20.
        (_balance("4 Al + 3 O2 -> 2 Al2O3"), ("3, 2, 4", "2, 2, 2", "1, 1, 1", "4, 3, 2"), 3),
        (_balance("2 H2 + O2 -> 2 H2O"), ("2:1:2", "1:1:1", "2:2:1"), 0),
        # Another operation's answer, or options that are no coefficients: no verdict.
        (_balance("4 Al + 3 O2 -> 2 Al2O3", op="molar_mass"), ("4, 3, 2", "1, 1, 1"), None),
        (_balance("4 Al + 3 O2 -> 2 Al2O3"), ("4 Al", "3 O2"), None),
        # A check's answer is a sentence: "No, … Balanced: 4 Al" is no coefficient of 1
        # (review of #2877).
        (
            _balance("No, it is not balanced. Balanced: 4 Al + 3 O2 -> 2 Al2O3", target="check"),
            ("4, 3, 2", "1, 3, 2", "2, 3, 1"),
            None,
        ),
        (
            _balance("No, it is not balanced. Balanced: 4 Al + 3 O2 -> 2 Al2O3"),
            ("4, 3, 2", "1, 3, 2", "2, 3, 1"),
            None,
        ),
        # A count that is not the equation's species: none holds it.
        (_balance("4 Al + 3 O2 -> 2 Al2O3"), ("4, 3", "2, 1"), None),
    ],
)
def test_a_balances_coefficients(
    block: Any, options: tuple[str, ...], expected: int | None
) -> None:
    question = "Balance the equation. What are the coefficients from left to right?"
    assert coefficients_holding(block, question, options) == expected


@pytest.mark.parametrize(
    "question",
    [
        "Balance: N2 + H2 -> NH3. Give the coefficients from right to left.",
        "Balance N2 + H2 -> NH3, products first.",
        "Balance it and give the coefficients of NH3, H2 and N2 in that order.",
        "Balance N2 + H2 -> NH3. What are the coefficients of NH3, N2 and H2?",
        "Balance N2 + H2 -> NH3 and give the coefficients from right-to-left.",
        "Balance N2 + H2 -> NH3, left to right. What is the ratio of NH3 to N2?",
    ],
)
def test_a_balance_asked_in_another_order_is_never_read(question: str) -> None:
    # Right to left, N2 + 3 H2 -> 2 NH3 is "2, 3, 1": "1, 3, 2" would key the wrong one
    # (review of #2877).
    block = _balance("N2 + 3 H2 -> 2 NH3")
    assert coefficients_holding(block, question, ("1, 3, 2", "2, 3, 1")) is None


_FACTORED = ("$(2x + 1)(x + 3)$", "$(2x + 3)(x + 3)$", "$(x + 3)(x + 1)$", "$(2x + 3)(x + 1)$")


@pytest.mark.parametrize(
    ("answer", "options", "expected"),
    [
        # Live chat, 2026-12-08: SymPy's (x + 1)(2x + 3) is the card's (2x + 3)(x + 1).
        ("\\left(x + 1\\right) \\left(2 x + 3\\right)", _FACTORED, 3),
        # A sign moved between the factors is the same factorisation.
        (
            "\\left(x - 3\\right) \\left(x - 2\\right)",
            ("(x + 2)(x + 3)", "(3 - x)(2 - x)", "(x - 1)(x - 6)"),
            1,
        ),
        # A repeated factor written twice or as a power.
        ("\\left(x + 1\\right)^{2}", ("(x + 1)(x + 1)", "(x - 1)^2", "x^2 + 1"), 0),
        # A number moved into a factor leaves it unfinished: only 2(x + 1)² holds.
        ("2 \\left(x + 1\\right)^{2}", ("2(x + 1)^2", "(2x + 2)(x + 1)", "(x + 1)^2"), 0),
        # A common factor and two others: SymPy's answer read as written, never with the 2
        # moved into a factor, so (2x - 6)(x + 3) is unfinished (review of #2960).
        (
            "2 \\left(x - 3\\right) \\left(x + 3\\right)",
            ("(2x - 6)(x + 3)", "2(x - 3)(x + 3)", "(x - 3)(x + 3)", "2(x - 9)(x + 1)"),
            1,
        ),
        (
            "3 \\left(x + 1\\right) \\left(x + 2\\right)",
            ("(3x + 3)(x + 2)", "3(x + 1)(x + 2)", "(x + 1)(x + 2)"),
            1,
        ),
        # Two options that both hold are two right options: the card cannot stand.
        (
            "\\left(x - 3\\right) \\left(x - 2\\right)",
            ("(x - 2)(x - 3)", "(2 - x)(3 - x)", "(x + 2)(x + 3)"),
            SEVERAL_HOLD,
        ),
        # Live chat, 2026-12-09: the same factors in two orders.
        (
            "\\left(2 x - 1\\right) \\left(3 x - 2\\right)",
            ("(2x - 1)(3x - 2)", "(3x - 1)(2x - 2)", "(3x - 2)(2x - 1)", "(6x - 1)(x - 2)"),
            SEVERAL_HOLD,
        ),
        # The expanded polynomial is no factorisation.
        ("\\left(x + 1\\right) \\left(2 x + 3\\right)", ("2x^2 + 5x + 3", "(x + 3)(x + 1)"), None),
        # An option in words: no verdict.
        ("\\left(x + 1\\right) \\left(2 x + 3\\right)", (*_FACTORED[:3], "None of these"), None),
    ],
)
def test_the_one_option_that_is_the_factorisation(
    answer: str, options: tuple[str, ...], expected: int | None
) -> None:
    question = "What is the factored form of the expression?"
    assert option_holding(_block(answer), options, "Factor it.") == expected
    assert option_holding(_block(answer), options, question) == expected


def test_a_simplification_written_as_a_product_holds_no_option() -> None:
    # x² + x is as right as x(x + 1) for "Simplify": only a factoring holds the product.
    block = _block("x \\left(x + 1\\right)")
    assert option_holding(block, ("x^2 + x", "x(x + 1)", "x + 1"), "Simplify x(x+2) - x") is None


# Live chat, 2026-12-09: "D" to "the fully factored form of 4x² - 49" was told "the signs
# inside the two brackets need to be opposite"; D's signs are, its slip is 4x² as 4x · x.
def test_each_wrong_factorisation_says_what_it_multiplies_out_to() -> None:
    options = ("(2x + 7)(2x - 7)", "(2x + 7)(2x + 7)", "(2x - 7)²", "(4x + 7)(x - 7)")
    worked = option_workings(
        _block("(2x + 7)(2x - 7)"), options, "What is the fully factored form of 4x² - 49?"
    )
    assert worked[0] is None
    assert worked[3] == "multiplies out to $4 x^{2} - 21 x - 49$, not $4 x^{2} - 49$"
    # A factor left inside a bracket multiplies back: it is not fully factored.
    unfinished = option_workings(
        _block("2 (x - 3) (x + 3)"),
        ("2(x + 3)(x - 3)", "(2x + 6)(x - 3)"),
        "What is the fully factored form of 2x² - 18?",
    )
    assert unfinished == (None, "multiplies out to $2 x^{2} - 18$ too, but is not fully factored")


def test_each_wrong_antiderivative_says_what_it_differentiates_to() -> None:
    worked = option_workings(
        _block("x \\sin{\\left(x \\right)} + \\cos{\\left(x \\right)} + C", antiderivative=True),
        ("$x \\sin x + \\cos x + C$", "$x\\sin x - \\cos x + C$"),
        "Evaluate the integral of x cos x dx",
    )
    assert worked == (None, "differentiates to $x \\cos {x} + 2 \\sin {x}$, not $x \\cos {x}$")


def test_a_card_that_asks_no_factoring_works_out_nothing() -> None:
    assert option_workings(_block("x^{2} + 2 x + 1"), ("$(x+1)^2$", "$x^2+1$"), "Expand") == ()


def test_a_command_right_after_a_letter_reads_as_tex_does() -> None:
    # "x\sin x" is x times sin x, never one word "xsin".
    assert read_tex("x\\sin(x) - \\cos(x)") == read_tex("x \\sin(x) - \\cos(x)")


def test_an_absolute_value_antiderivative_is_differentiated_over_the_reals() -> None:
    # Review of #2969: over a complex x, ln|x| differentiated to re(x), im(x) and a Piecewise.
    worked = option_workings(
        _block("\\ln{\\left|x \\right|} + C", antiderivative=True),
        ("$\\ln|x| + C$", "$-\\frac{1}{x^2} + C$"),
        "Evaluate the integral of 1/x dx",
    )
    assert worked == (None, "differentiates to $\\frac{2}{x^{3}}$, not $\\frac{1}{x}$")
    # One whose derivative is still no plain function says nothing.
    two_logs = option_workings(
        _block(
            "\\frac{\\ln{\\left|x - 1 \\right|}}{2} - \\frac{\\ln{\\left|x + 1 \\right|}}{2} + C",
            antiderivative=True,
        ),
        ("$\\frac{1}{2}\\ln|x+1| - \\frac{1}{2}\\ln|x-1| + C$",),
        "Evaluate the integral of 1/(x^2 - 1) dx",
    )
    assert all("re(" not in (line or "") and "Piecewise" not in (line or "") for line in two_logs)
