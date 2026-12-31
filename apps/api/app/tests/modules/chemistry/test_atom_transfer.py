from collections import Counter

import pytest

from app.modules.chemistry.block import checked_chemistry
from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.scene import balance_scene
from app.modules.chemistry.schemas.scene import TitrationScene
from app.modules.chemistry.solvers import solve_chemistry


@pytest.mark.parametrize(
    ("equation", "start", "end"),
    [
        ("CH4 + O2 -> CO2 + H2O", ["CHHHH", "OO", "OO"], ["COO", "HHO", "HHO"]),
        ("Fe + O2 -> Fe2O3", ["Fe"] * 4 + ["OO"] * 3, ["FeFeOOO"] * 2),
    ],
)
def test_each_atom_has_a_formula_unit_on_each_side(
    equation: str, start: list[str], end: list[str]
) -> None:
    scene = balance_scene(equation)
    assert scene and scene.transfers
    for field, expected in (("reactant", start), ("product", end)):
        groups = [""] * len(expected)
        for atom in scene.transfers:
            groups[getattr(atom, field)] += atom.element
        assert groups == expected
    assert Counter(atom.element for atom in scene.transfers) == {
        r.element: r.left for r in scene.rows
    }


@pytest.mark.parametrize("equation", ["Na+ + Cl- -> NaCl", "C8H18 + O2 -> CO2 + H2O"])
def test_large_and_ionic_equations_keep_only_the_tally(equation: str) -> None:
    scene = balance_scene(equation)
    assert scene and scene.transfers is None and scene.rows


def test_neutralization_shows_the_actual_endpoint_without_inventing_ph() -> None:
    intent = extract_chemistry_intent(
        "What volume of 0.100 M NaOH will neutralize 25.0 mL of 0.200 M HCl?"
    )
    assert intent
    result = solve_chemistry(intent)
    scene = result.scene
    assert isinstance(scene, TitrationScene)
    start, end = scene.anchors
    assert start.detail and "25.0 mL" in start.detail
    assert end.value == result.answer and "50.0 mL" in result.answer
    assert end.ph is None


@pytest.mark.parametrize(
    ("equation", "animated"),
    [("H2 + O2 -> H2O", True), ("C8H18 + O2 -> CO2 + H2O", False)],
)
def test_model_is_told_which_visual_the_solver_actually_attaches(
    equation: str, animated: bool
) -> None:
    intent = extract_chemistry_intent(f"Balance {equation}.")
    assert intent
    block = checked_chemistry(intent)
    assert block and block.result.scene
    assert ("includes an animation" in block.prompt_text) is animated
    assert ("static chemistry card" in block.prompt_text) is not animated
