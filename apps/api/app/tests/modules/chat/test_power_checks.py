"""The answer, working and substitutions must use the same solutions."""

import pytest

from app.core.config import Settings
from app.modules.math.schemas import MathIntent
from app.modules.math.tools.block.algebra import _verified_block_equation
from app.services.text.md_fence_scan import iter_closed_fences
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import route_case, saved_reply


@pytest.mark.parametrize(
    ("message", "values"),
    [
        (
            "(1) Solve x^3=8. (2) Solve y^4=16. Check both answers.",
            [("x = 2", 1), (r"y = \pm 2", 2)],
        ),
        ("Solve 2x^3+5=-49 and t^2=16. Check both answers.", [("x = -3", 1), (r"t = \pm 4", 2)]),
        ("Solve 2x^3+5=-49 and x^4=16. Check both answers.", [("x = -3", 1), (r"x = \pm 2", 2)]),
        ("Solve x^5=32 and check.", [("x = 2", 1)]),
        ("Solve x^6=64 and check.", [(r"x = \pm 2", 2)]),
        (
            "Solve x^4=16 over the complex numbers and check all roots.",
            [(r"x = \pm 2 \text{ or } x = \pm 2 i", 4)],
        ),
        (
            "Solve x^4=16 for x over the complex numbers and check all roots.",
            [(r"x = \pm 2 \text{ or } x = \pm 2 i", 4)],
        ),
        ("Solve x^4=16 for x over the real numbers and check.", [(r"x = \pm 2", 2)]),
        ("Solve x^4=0 and check.", [("x = 0", 1)]),
    ],
)
async def test_power_steps_end_with_checks_only_for_the_roots_shown(
    message: str, values: list[tuple[str, int]]
) -> None:
    route = await route_case(Case("power-checks", "math", message, Expect(), ""))
    assert route.instant_text
    saved = await saved_reply(route)
    for reply in (route.instant_text, saved):
        for section, (answer, count) in zip(reply.split("\n---\n"), values, strict=True):
            [(start, end, card)] = iter_closed_fences(section, "answer")
            assert card.strip().splitlines()[-1] == answer
            if reply == saved:
                assert "verified: true" in card
            assert "**1. " in section[:start]
            if count == 4:
                assert r"k=0,1,\ldots,3" in section[:start]
            check = section[end:].lstrip()
            assert check.startswith("**Check**")
            assert check.count(r"\text{(true)}") == count
            if count > 1:
                assert check.count(r"\text{For }") == count
            if "-49" in section:
                assert r"2 \left(-3\right)^{3} + 5 = -49" in check


@pytest.mark.parametrize(("complex_requested", "count"), [(False, 2), (True, 4)])
def test_check_respects_the_equations_domain(complex_requested: bool, count: int) -> None:
    intent = MathIntent(kind="equation", lhs="x^4", rhs="16", variable="x")
    intent._request_text = (
        "Solve x^4=16 over the complex numbers" if complex_requested else "Solve x^4=16"
    )
    block = _verified_block_equation(intent, Settings.model_validate({}), [])
    assert block and block.check_latex and block.canonical_answer
    assert block.check_latex.count(r"\text{For }") == count
    assert (" i" in block.check_latex) == complex_requested
    assert (" i" in block.canonical_answer) == complex_requested


async def test_no_real_root_gets_a_proof_then_the_next_part_gets_a_substitution() -> None:
    message = "(1) Solve x^2+1=0 over the real numbers. (2) Solve 4y=20. Check both answers."
    route = await route_case(Case("domain-check", "math", message, Expect(), ""))
    assert route.instant_text
    for reply in (route.instant_text, await saved_reply(route)):
        first, second = reply.split("\n---\n")
        [(_, end, body)] = iter_closed_fences(first, "answer")
        assert "no real solution" in body
        assert first[:end].count(r"\notin \mathbb{R}") == 2
        assert first[end:].lstrip().startswith("**Check**")
        assert r"\Delta = -4 < 0" in first[end:]
        assert "Substitute" not in first[end:]
        [(_, end, body)] = iter_closed_fences(second, "answer")
        assert "y = 5" in body
        assert second[end:].lstrip().startswith("**Check**")
        assert "20 = 20" in second[end:]


@pytest.mark.parametrize(
    "message",
    [
        "Solve sin(x)=2 over the complex numbers and check.",
        "Solve x^4=16 over the integers and check.",
        "Solve x^4=16 over the complex numbers and check only the positive roots.",
        "Solve x^4=16 over the real numbers and check y.",
    ],
)
async def test_a_check_does_not_override_unknown_constraints(message: str) -> None:
    route = await route_case(Case("check-constraints", "math", message, Expect(), ""))
    assert not route.instant_text


def test_a_sole_negative_root_is_reached_with_its_sign() -> None:
    # 2 is a fourth root of 16 too, and makes the original denominator zero.
    intent = MathIntent(kind="equation", lhs="(x-2)*x^4/(x-2)", rhs="16", variable="x")
    intent._request_text = "Solve (x-2)*x^4/(x-2)=16 and check"
    block = _verified_block_equation(intent, Settings.model_validate({}), [])
    assert block and block.canonical_answer
    assert "-2" in block.canonical_answer and r"\pm" not in block.canonical_answer
    formulas = [step.formula for step in block.key_steps]
    assert r"x = \pm \sqrt[4]{16}" in formulas
    assert r"x = \sqrt[4]{16}" not in formulas


def test_rejected_roots_are_not_substituted_or_approximated() -> None:
    # x=0 solves the simplified equation but makes the original denominator zero.
    intent = MathIntent(
        kind="equation", lhs="x^3/x", rhs="x", variable="x", school_op="exact_and_decimal"
    )
    intent._request_text = "Solve x^3/x=x. Give an exact answer and decimal approximation."
    block = _verified_block_equation(intent, Settings.model_validate({}), [])
    assert block and block.canonical_answer and block.check_latex and block.direct_reply
    assert r"x = 1" in block.canonical_answer
    assert block.check_latex.count(r"\text{(true)}") == 1
    assert r"\left(0\right)" not in block.check_latex
    assert block.direct_reply.count(r"\approx") == 1


@pytest.mark.parametrize(
    "message",
    [
        "Solve 2x=6 and 3x=12. Check both equations.",
        "Solve x+y=10 and x-y=2. Check both answers.",
        "Solve x^2=4 and y=2x. Check both answers.",
    ],
)
def test_linked_equations_stay_together(message: str) -> None:
    from app.modules.chat.turn_prep.intents import plan_turn

    assert not plan_turn(message).multi
