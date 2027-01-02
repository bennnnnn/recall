"""Electrostatics: Coulomb's law between two charges."""

from __future__ import annotations

import re

from app.modules.physics.extractors.assignments import strip_param_assignments
from app.modules.physics.extractors.charge_pairs import CHARGE_PAIR_CUES, charge_values
from app.modules.physics.extractors.cues import (
    _has_cue_either_case,
)
from app.modules.physics.extractors.field_medium import charge_moved, material_field
from app.modules.physics.extractors.school_extensions import blocks_field
from app.modules.physics.extractors.stated_values import (
    find_value_with_specific_unit,
)
from app.modules.physics.extractors.unit_patterns import LENGTH_UNIT_PATTERN
from app.modules.physics.field_lines.stated import named_signs, stated_charges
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


# A third source beside the two measured charges: counted, or one amount said of two bodies.
_MORE_SOURCES = re.compile(
    r"\b(?:(?:three|four|five|six|[3-9])\s+"
    r"(?:(?:small|point|identical|equal|charged|conducting|metal|other)\s+){0,4}"
    r"(?:charges|spheres|balls|particles|ions|bodies|objects)|(?:a|the)\s+third)\b"
    # "Both have positive charge" only describes the pair.
    r"|\bboth\s+(?:carry|have|hold|bear)\s+(?:(?:an?|charges?|of|positive|negative)\s+){0,4}"
    r"[-+\u2212]?\d",
    re.I,
)
_OPPOSITE = re.compile(
    r"\b(?:opposite(?:ly)?|unlike)\s+(?:in\s+)?(?:signs?|charg\w*|polarities)\b", re.I
)


def _signed_measurements(text: str) -> list[tuple[float, str]]:
    """Match measurements to the same signed sources the diagram will label."""
    values = charge_values(text)
    sources = stated_charges([text])
    # A charge written only as q acts on the pair too, and its size is not known.
    symbolic = any(c.kind == "q" for c in sources)
    if symbolic or len(sources) != len(values) or charge_moved(text):
        return []
    # "A carries +2 μC; B and C both carry +3 μC" measures two charges of three.
    if len(values) == 2 and _MORE_SOURCES.search(text):
        return []
    # A set of signs need not identify which measurement has which sign.
    # Avoid silently assigning positive labels to an unresolved pair.
    if any(not c.named for c in sources):
        words = named_signs([_CONVENTION.sub("", text)], None)
        # "Both have positive charge" says what an unsigned amount already means.
        unplaced = words and -1 in words[0] and len(words[0]) > sum(c.named for c in sources)
        if _OPPOSITE.search(text) or unplaced:
            return []
    return [(c.sign * abs(q), unit) for (q, unit), c in zip(values, sources, strict=True)]


# A sign convention signs no charge: "take attraction as negative", "a negative sign means …".
_CONVENTION = re.compile(
    r"\b(?:take|taking|treat|consider|count|use|let)\b[^.;?!]{0,60}\b(?:as|be)\s+(?:positive|negative)\b"
    r"|\b(?:positive|negative)\s+(?:sign|value|answer|force|result)\s+"
    r"(?:means?|indicates?|shows?|is|represents?)\b"
    r"|\bpositive\s+or\s+negative\b",
    re.I,
)
# The point-charge law never holds for these, however their charges are written.
_EXTENDED = re.compile(r"\b(?:capacitors?|plates?|rods?|rings?|wires?|dis[ck]s?|sheets?)\b", re.I)
_OTHER_FORCE = (
    r"(?:gravit\w*|weight|friction\w*|normal|magnetic|lorentz|spring|tension|buoyan\w*|drag|lift"
    r"|centripetal|applied|external|nuclear|contact|resistive|reaction|thrust|table|floor|string"
    r"|rope|thread|wall|ground|surface|air|earth)"
)
_OTHER_BEFORE = re.compile(rf"\b{_OTHER_FORCE}(?:\s+\w+)?$", re.I)
_OTHER_AFTER = re.compile(
    rf"^\s*(?:(?:of|due\s+to|from|exerted\s+by|by|that)\s+)?(?:(?:the|a|an)\s+)?{_OTHER_FORCE}\b",
    re.I,
)
_ELECTRIC_BEFORE = re.compile(
    r"\b(?:electric(?:al)?|electrostatic|coulomb(?:'s)?|the|a|is|are|of|net|mutual|attractive"
    r"|repulsive|resultant|resulting|total|overall|interaction)$"
)


def _electric_interaction(text: str, *, named: bool) -> bool:
    """Read the interaction modifying force independently of the requested properties.
    ``named``: the message says the charges are electric's, so only another interaction's
    name refuses; else the words before "force" must be among those an electric one takes."""
    ask = ask_clause(text) or text
    # Only the requested force owns the interaction. A later request to
    # illustrate force vectors does not change the quantity to solve for.
    force = re.search(r"\bforces?\b", ask)
    if force is None:
        return named
    prefix = ask[: force.start()].rstrip()
    if _OTHER_BEFORE.search(prefix) or _OTHER_AFTER.match(ask[force.end() :]):
        return False
    return named or not prefix or _ELECTRIC_BEFORE.search(prefix) is not None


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
    if "dipole" in lower or ("point" not in lower and _EXTENDED.search(cleaned)):
        return None
    charges = _signed_measurements(cleaned)
    if not named and len(charges) != 2:
        return None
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
    if not _electric_interaction(lower, named=named):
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
