"""A given written rounded is worked at its own value: the working never carries its rounding.

STEM round, 2026-12-06 (lena n128): "Two trains 300 km apart travel toward each other at 70
km/h and 80 km/h. When do they meet?" was worked from the rows' 19.4444 and 22.2222 m/s to
41.6666 m/s and t = 7200.01 s, and carded "7200 s (120 min)": the time is exactly 2 h.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.modules.physics.block import build_verified_physics_block
from app.modules.physics.direct import maybe_direct_physics_reply
from app.modules.physics.extract import extract_physics_intent
from app.services.law_binding.reduction import reduce_substitution

_TRAINS = (
    "Two trains 300 km apart travel toward each other at 70 km/h and 80 km/h. When do they meet?"
)


def _reply(question: str) -> str:
    intent = extract_physics_intent(question)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block is not None
    reply = maybe_direct_physics_reply(block, question)
    assert reply is not None
    return reply


def test_the_trains_meet_after_two_hours_worked_without_rounding() -> None:
    reply = _reply(_TRAINS)
    assert "7200.01" not in reply and "41.6666" not in reply
    assert r"$t = 7200\,\mathrm{s}$" in reply
    assert r"41.67\,\mathrm{m/s}" in reply
    # The givens are still shown as written, and the card reads in hours.
    assert r"19.4444\,\mathrm{m/s} + 22.2222\,\mathrm{m/s}" in reply
    assert r"(\text{2 h})" in reply


def test_the_verified_lines_the_model_reads_are_worked_without_rounding() -> None:
    # The block's own text, which the model is given when it writes the reply (review of #2900).
    intent = extract_physics_intent(_TRAINS)
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block is not None
    assert r"41.67\,\mathrm{m/s}" in block.text and r"$t = 7200\,\mathrm{s}$" in block.text
    assert "7200.01" not in block.text and "41.6666" not in block.text


def test_a_rounded_spelling_is_worked_at_its_value_and_shown_as_written() -> None:
    exact = {19.4444: 70 / 3.6, 22.2222: 80 / 3.6}
    reduction = reduce_substitution(
        "t", r"\frac{300000}{19.4444 + 22.2222}", lambda value: f"{value:.6g}", exact=exact
    )
    assert reduction is not None
    assert reduction.rows == ("t = \\frac{300000}{41.6667}",)
    assert abs(reduction.value - 7200) < 1e-9
    without = reduce_substitution("t", r"\frac{300000}{19.4444 + 22.2222}", lambda v: f"{v:.6g}")
    assert without is not None and without.rows == ("t = \\frac{300000}{41.6666}",)


@pytest.mark.parametrize(
    ("question", "end", "never"),
    [
        # 100 µF is 9.999999999999999e-05 F in floating point: written 0.0001, worked at 0.0001.
        (
            "What is the energy stored in a 100 µF capacitor charged to 50 V?",
            r"$U = 0.125\,\mathrm{J}$",
            r"$U = 0.13\,\mathrm{J}$",
        ),
        # 120 rpm is written 12.5664 rad/s and is 4π rad/s.
        (
            "A wheel turns at 120 rpm. What is its period?",
            r"$T = 0.5\,\mathrm{s}$",
            "0.499999",
        ),
    ],
)
def test_a_working_ends_on_its_exact_value(question: str, end: str, never: str) -> None:
    reply = _reply(question)
    assert end in reply and never not in reply
