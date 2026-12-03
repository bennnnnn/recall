"""A question line no longer drops the verified physics card or its scene.

``validate_physics_fences`` used to look for the exact display string and, when
it was missing and any line ended with "?", returned the prose alone: "Want the
max height too?" cost the reply its card and simulation, and a wrong range in
the prose stood unchallenged.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.fence import validate_physics_fences
from app.modules.physics.reply_policy import PHYSICS_SHORT_HINT
from app.services.solving import VerifiedPhysicsBlock
from app.services.stem.answer_fence import UNCHECKED_ANSWER_MARKER, VERIFIED_ANSWER_MARKER

_RANGE = "A ball is thrown at 20 m/s at 30 degrees. Find the range. Ignore air resistance."


@pytest.fixture(scope="module")
def projectile() -> VerifiedPhysicsBlock:
    intent = extract_physics_intent(_RANGE)
    assert intent is not None
    verified = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert verified is not None
    assert verified.display_answer == "35.31\\,\\mathrm{m}"
    return verified


def _card(verified: VerifiedPhysicsBlock) -> str:
    return f"```answer\n{VERIFIED_ANSWER_MARKER}\n{verified.display_answer}\n```"


def test_a_follow_up_offer_keeps_the_card_and_the_scene(
    projectile: VerifiedPhysicsBlock,
) -> None:
    prose = (
        "$R = \\frac{20^2 \\sin 60^\\circ}{9.81}$  \n$R = 35.3\\ \\text{m}$\n\n"
        "Want me to find the maximum height too?"
    )
    out = validate_physics_fences(prose, verified=projectile)
    assert _card(projectile) in out
    assert "```simulation" in out
    assert "Want me to find the maximum height too?" in out
    assert "The verified answer is" not in out


def test_a_wrong_value_before_a_question_is_corrected(projectile: VerifiedPhysicsBlock) -> None:
    prose = (
        "$R = \\frac{20^2 \\sin 30^\\circ}{9.81} = 20.4\\ \\text{m}$\n\n"
        "Want me to find the maximum height too?"
    )
    out = validate_physics_fences(prose, verified=projectile)
    correction = "The verified answer is $35.31\\,\\mathrm{m}$."
    assert correction in out
    assert out.index(correction) < out.index(_card(projectile))
    assert "```simulation" in out


def test_an_answer_giving_the_asked_quantity_another_value_keeps_it_unchecked(
    projectile: VerifiedPhysicsBlock,
) -> None:
    """The Answer writes the range, R, one value, another than the card's: the two read the
    question differently, so neither is checked and the scene of the server's reading goes
    (it was the verified card under "The verified answer is" until 2026-11-13)."""
    prose = (
        "**Given**  \n$v_0 = 20\\ \\text{m/s}$\n\n**Formula**  \n"
        "$R = \\frac{v_0^2 \\sin 2\\theta}{g}$\n\n**Answer**  \n$R = 20.4\\ \\text{m}$"
    )
    out = validate_physics_fences(prose, verified=projectile)
    assert f"**Answer**\n\n```answer\n{UNCHECKED_ANSWER_MARKER}\nR = 20.4" in out
    assert VERIFIED_ANSWER_MARKER not in out
    assert "```simulation" not in out


@pytest.mark.parametrize(
    ("prose", "checked"),
    [
        # Third review (2026-11-13): the given final speed beside the asked initial one is no
        # contradiction; the card's symbol is v_i, its subscript part of it.
        ("**Answer**\nWith $v = 20$ m/s, $u = 10$ m/s.\n", True),
        ("**Answer**\n$v_i = 17.3$ m/s\n", False),
    ],
)  # fmt: skip
def test_only_one_other_value_for_the_card_symbol_unchecks_it(prose: str, checked: bool) -> None:
    question = (
        "A car reaches 20 m/s after accelerating uniformly at 2 m/s² over a distance of 75 m. "
        "What was its initial speed?"
    )
    intent = extract_physics_intent(question)
    assert intent is not None
    verified = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert verified is not None
    out = validate_physics_fences(prose, verified=verified)
    assert (VERIFIED_ANSWER_MARKER in out) is checked
    assert (UNCHECKED_ANSWER_MARKER in out) is not checked


def test_a_restated_answer_line_gives_way_to_the_card(projectile: VerifiedPhysicsBlock) -> None:
    prose = "**Formula**  \n$R = \\frac{v_0^2 \\sin 2\\theta}{g}$\n\n**Answer**  \n$R = 35.3\\ \\text{m}$"
    out = validate_physics_fences(prose, verified=projectile)
    assert "$R = 35.3\\ \\text{m}$" not in out
    assert "**Answer**\n\n" + _card(projectile) in out
    assert "The verified answer is" not in out


def test_steps_under_the_answer_heading_move_above_the_card(
    projectile: VerifiedPhysicsBlock,
) -> None:
    """The card used to follow the model's Answer lines, so its box held the working."""
    prose = (
        "**Formula**  \n$R = \\frac{v_0^2 \\sin 2\\theta}{g}$\n\n**Answer**  \n"
        "$R = \\frac{20^2 \\sin 60^\\circ}{9.81}$  \n$R = \\frac{346.4}{9.81}$  \n"
        "$R \\approx 35.3\\ \\text{m}$\n\nThe ball lands about 35 m away."
    )
    out = validate_physics_fences(prose, verified=projectile)
    heading = out.index("**Answer**\n\n" + _card(projectile))
    assert out.index("$R = \\frac{20^2 \\sin 60^\\circ}{9.81}$") < heading
    assert out.index("$R = \\frac{346.4}{9.81}$") < heading
    assert "$R \\approx 35.3\\ \\text{m}$" not in out
    assert out.count("**Answer**") == 1
    assert out.index("The ball lands about 35 m away.") > heading
    assert "```simulation" in out


def test_a_clarifying_question_with_no_result_still_gets_no_card(
    projectile: VerifiedPhysicsBlock,
) -> None:
    prose = "Is the ball launched from the ground or from a cliff?"
    out = validate_physics_fences(prose, verified=projectile)
    assert "```answer" not in out
    assert PHYSICS_SHORT_HINT not in out


def test_the_card_carries_the_server_marker(projectile: VerifiedPhysicsBlock) -> None:
    out = validate_physics_fences(
        "The range follows from the projectile formula.", verified=projectile
    )
    assert out.count(_card(projectile)) == 1


def test_finalizing_twice_changes_nothing(projectile: VerifiedPhysicsBlock) -> None:
    once = validate_physics_fences("The range is $35.3\\ \\text{m}$.", verified=projectile)
    assert validate_physics_fences(once, verified=projectile) == once
