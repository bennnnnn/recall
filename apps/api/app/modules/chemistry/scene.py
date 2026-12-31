"""Server-owned teaching scenes for balance, neutralization and VSEPR.

Stoichiometry, ICE, titration curves, and galvanic scenes are built inside the
solver that already computed those numbers. This module does not parse
formatted answers or run a second calculation.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from app.modules.chemistry.equations import balance_equation
from app.modules.chemistry.lewis import lewis_structure
from app.modules.chemistry.schemas import ChemistryIntent
from app.modules.chemistry.schemas.scene import (
    AtomTransfer,
    BalanceRow,
    BalanceScene,
    ChargeTally,
    ChemistryScene,
    TitrationAnchor,
    TitrationScene,
    VseprScene,
)
from app.modules.chemistry.species import parse_species

if TYPE_CHECKING:
    # The solvers package imports this module when it loads (solver attaches scenes).
    from app.modules.chemistry.solvers.types import ChemistryResult


def attach_scene(intent: ChemistryIntent, result: ChemistryResult) -> ChemistryResult:
    if result.scene is not None:
        return result
    if intent.chemistry_op == "vsepr" and intent.formula and "," in intent.formula:
        scenes = [vsepr_scene(formula.strip()) for formula in intent.formula.split(",")]
        drawn = [scene for scene in scenes if scene is not None]
        if len(drawn) != len(scenes) or not drawn:
            return result
        return replace(result, scene=drawn[0], more_scenes=tuple(drawn[1:]))
    if intent.chemistry_op in ("titration_volume", "titration_concentration"):
        # A neutralization law determines the endpoint, not the pH between samples.
        return replace(
            result,
            scene=TitrationScene(
                title="Titration",
                region=result.formula_name,
                anchors=[
                    TitrationAnchor(label="start", detail=" · ".join(result.given)),
                    TitrationAnchor(label="equivalence", value=result.answer),
                ],
            ),
        )
    scene = _scene(intent)
    if scene is None:
        return result
    return replace(result, scene=scene)


def _scene(intent: ChemistryIntent) -> ChemistryScene | None:
    op = intent.chemistry_op
    if op == "balance" and intent.equation:
        return balance_scene(intent.equation)
    if op == "vsepr" and intent.formula:
        return vsepr_scene(intent.formula)
    return None


# Bound expansion before allocating a single dot. Charged species need an ionic
# representation, so keep their charge tally alone.
_MAX_ATOMS = 24


def _tally(side: dict[str, int]) -> tuple[dict[str, int], int, dict[str, list[int]] | None] | None:
    atoms: dict[str, int] = {}
    charge = 0
    groups: dict[str, list[int]] | None = {}
    first = total = 0
    for label, coefficient in side.items():
        species = parse_species(label, coefficient_already_removed=True)
        if species is None:
            return None
        charge += species.charge * coefficient
        if species.charge or not species.composition:
            groups = None
        for element, count in species.composition.items():
            atoms[element] = atoms.get(element, 0) + count * coefficient
            total += count * coefficient
            if total > _MAX_ATOMS:
                groups = None
            if groups is not None:
                groups.setdefault(element, []).extend(
                    unit for unit in range(first, first + coefficient) for _ in range(count)
                )
        first += coefficient
    return atoms, charge, groups


def balance_scene(equation: str) -> BalanceScene | None:
    balanced = balance_equation(equation)
    if not balanced.balanced:
        return None
    left = _tally(balanced.reactants)
    right = _tally(balanced.products)
    if left is None or right is None:
        return None
    left_atoms, left_charge, sources = left
    right_atoms, right_charge, targets = right
    transfers = None
    if sources and targets and left_atoms == right_atoms:
        transfers = [
            AtomTransfer(element=element, reactant=i, product=j)
            for element, units in sources.items()
            for i, j in zip(units, targets[element], strict=True)
        ]
    elements = list(dict.fromkeys((*left_atoms, *right_atoms)))
    rows = [
        BalanceRow(
            element=element, left=left_atoms.get(element, 0), right=right_atoms.get(element, 0)
        )
        for element in elements
    ]
    return BalanceScene(
        title="Atom tally",
        rows=rows,
        transfers=transfers,
        charge=ChargeTally(left=left_charge, right=right_charge),
    )


def vsepr_scene(formula: str) -> VseprScene | None:
    structure = lewis_structure(formula)
    if structure is None:
        return None
    return VseprScene(
        title=formula,
        central=structure.central,
        terminals=list(structure.terminal_elements),
        lone_pairs=structure.central_lone_pairs,
        geometry=structure.geometry,
        bond_angle=structure.bond_angle,
        electron_geometry=structure.electron_geometry,
        ideal_angle=structure.ideal_angle,
    )
