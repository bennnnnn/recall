"""Electrostatics: Coulomb's law between two charges."""

from __future__ import annotations

import re

from app.modules.physics.extractors.assignments import strip_param_assignments
from app.modules.physics.extractors.charge_pairs import CHARGE_PAIR_CUES, charge_values
from app.modules.physics.extractors.cues import (
    _has_cue_either_case,
)
from app.modules.physics.extractors.field_medium import material_field
from app.modules.physics.extractors.school_extensions import blocks_field
from app.modules.physics.extractors.stated_values import (
    find_value_with_specific_unit,
)
from app.modules.physics.extractors.unit_patterns import LENGTH_UNIT_PATTERN
from app.modules.physics.field_lines.stated import stated_charges
from app.modules.physics.givens import scan_givens
from app.modules.physics.schemas import PhysicsIntent
from app.services.law_binding.ask import ask_clause
from app.services.law_binding.units import dimension_of
from app.services.text.text_match import has_equation

_ELECTROSTATICS_CUES = (
    "electrostatic",
    "electric force",
    "coulomb force",
    "coulomb's law",
    "coulomb law",
    "point charge",
    "electric field",
    "electric potential",
    "electric potential energy",
)

_ELECTROSTATICS_CUE_RES = CHARGE_PAIR_CUES
_COULOMB_CONSTANT = dimension_of("newton * meter ** 2 / coulomb ** 2")


def _extract_electrostatics_intent(cleaned: str) -> PhysicsIntent | None:
    # Two measured charges with a force request are sufficient evidence,
    # independently of how the pair is introduced.
    named = _has_cue_either_case(cleaned, _ELECTROSTATICS_CUES, _ELECTROSTATICS_CUE_RES)
    if not named and "force" not in cleaned.lower():
        return None
    if blocks_field(cleaned) or material_field(cleaned):
        return None
    if has_equation(strip_param_assignments(cleaned)):
        return None
    lower = cleaned.lower()
    # The axial dipole field is not the field of one of its charges.
    if "dipole" in lower:
        return None
    charges = charge_values(cleaned)
    if not named and len(charges) != 2:
        return None
    # Words can state a sign even where the printed number is unsigned.
    # Keep the extractor's units, and use the same signs as the field diagram.
    signs = [c.sign for c in stated_charges([cleaned]) if c.kind == "unit"]
    if len(charges) == len(signs):
        charges = [(sign * abs(q), unit) for (q, unit), sign in zip(charges, signs, strict=True)]
    separation = find_value_with_specific_unit(
        cleaned,
        LENGTH_UNIT_PATTERN,
        ("separated", "separation", "apart", "distance", "from"),
        require_keyword=True,
    )
    if separation is None or separation[0] <= 0:
        return None

    if "potential energy" in lower:
        if len(charges) != 2:
            return None
        return PhysicsIntent(
            kind="magnetism",
            physics_op="electric_potential_energy",
            physics_params={"q1": charges[0][0], "q2": charges[1][0], "r": separation[0]},
            physics_units={
                "q1": charges[0][1] or "C",
                "q2": charges[1][1] or "C",
                "r": separation[1] or "m",
            },
            operation="solve",
        )

    if "electric field" in lower:
        if len(charges) != 1:
            return None
        return PhysicsIntent(
            kind="magnetism",
            physics_op="electric_field",
            physics_params={"Q": charges[0][0], "r": separation[0]},
            physics_units={"Q": charges[0][1] or "C", "r": separation[1] or "m"},
            operation="solve",
        )

    if "electric potential" in lower:
        if len(charges) != 1:
            return None
        return PhysicsIntent(
            kind="magnetism",
            physics_op="electric_potential",
            physics_params={"Q": charges[0][0], "r": separation[0]},
            physics_units={"Q": charges[0][1] or "C", "r": separation[1] or "m"},
            operation="solve",
        )

    if ("force" not in lower and "coulomb" not in lower) or len(charges) != 2:
        return None
    # Measured charges only disambiguate an unqualified force. A named
    # interaction owns its own question even if the same bodies carry charge.
    ask = (ask_clause(lower) or "").strip()
    if (
        ask
        and "force" in ask
        and not re.search(
            r"^(?:(?:the|a|an|is|are|magnitude|of|mutual|attractive|repulsive|electric|"
            r"electrostatic|coulomb(?:'s)?)\s+)*forces?\b",
            ask,
        )
    ):
        return None
    params = {"q1": charges[0][0], "q2": charges[1][0], "r": separation[0]}
    units = {"q1": charges[0][1] or "C", "q2": charges[1][1] or "C", "r": separation[1] or "m"}
    stated = [given for given in scan_givens(cleaned) if given.dimension == _COULOMB_CONSTANT]
    if len(stated) > 1:
        return None
    if stated:
        # "k = 9.0e9 N·m²/C²": the answer the question works out uses its own constant.
        params["k_coulomb"], units["k_coulomb"] = stated[0].value, stated[0].unit
    return PhysicsIntent(
        kind="magnetism",
        physics_op="electric_force",
        physics_params=params,
        physics_units=units,
        operation="solve",
    )
