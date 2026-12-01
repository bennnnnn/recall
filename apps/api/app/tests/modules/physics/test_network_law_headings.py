"""Each formula of a resistor network's current under the law it is.

"A 6 Ω and a 3 Ω resistor are in parallel across 6 V. Find the current." headed both
1/R_p = 1/R_1 + 1/R_2 and I = V/R_p "Ohm's law" (pre-launch test, 2026-12-01): the catalog
named the operation by its last law. ``FormulaSpec.formula_laws`` names each formula.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.catalog import formula_spec
from app.modules.physics.direct import maybe_direct_physics_reply

_SETTINGS = Settings(math_tools_enabled=True)


def _reply(text: str) -> str:
    intent = extract_physics_intent(text)
    assert intent is not None
    block = build_verified_physics_block(intent, _SETTINGS)
    assert block is not None
    reply = maybe_direct_physics_reply(block, text)
    assert reply is not None
    return reply


def _under(reply: str, heading: str) -> str:
    return reply.split(f"**{heading}**", 1)[1].split("\n\n", 1)[0].strip()


@pytest.mark.parametrize(
    ("text", "network", "law"),
    [
        (
            "A 6 Ω and a 3 Ω resistor are in parallel across 6 V. Find the current.",
            "Parallel-resistance law",
            r"$\frac{1}{R_p} = \frac{1}{R_1} + \frac{1}{R_2}$",
        ),
        (
            "A 4 Ω and a 2 Ω resistor are in series across 12 V. Find the current.",
            "Series-resistance law",
            r"$R_s = \sum R_i$",
        ),
    ],
)
def test_the_network_and_ohms_law_each_head_their_own_formula(
    text: str, network: str, law: str
) -> None:
    reply = _reply(text)
    assert _under(reply, network) == law
    assert _under(reply, "Ohm's law").startswith("$I = \\frac{V}{R_")
    assert reply.index(f"**{network}**") < reply.index("**Ohm's law**")


@pytest.mark.parametrize(
    "operation", ["series_current", "parallel_current", "series_parallel_current"]
)
def test_a_network_s_formulas_are_named_one_law_each(operation: str) -> None:
    spec = formula_spec(operation)
    assert spec is not None
    assert spec.formula_laws[-1] == "Ohm's law"
