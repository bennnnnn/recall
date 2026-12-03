"""A condensed structural formula read as the molecule it writes (chemistry round, 2026-12-02:
"show it in 3D" after "Name CH3CH2CH2OH" drew nothing; PubChem knows no such name)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.chemistry import figure
from app.modules.chemistry.condensed import condensed_smiles


@pytest.mark.parametrize(
    ("written", "smiles"),
    [
        ("CH3CH2CH2OH", "CCCO"),
        ("CH₃CH₂CH₂OH", "CCCO"),
        ("CH2=CHCH3", "C=CC"),
        ("HC≡CH", "C#C"),
        ("CH3C#CCH3", "CC#CC"),
        ("CH3CH(OH)CH3", "CC(C)O"),
        ("CH3CH(CH3)CH2CH2CH3", "CCCC(C)C"),
        ("(CH3)3COH", "CC(C)(C)O"),
        ("CH3COCH2CH3", "CCC(C)=O"),
        ("CH3CHO", "CC=O"),
        ("CH3COOH", "CC(=O)O"),
        ("CH3COOCH2CH3", "CCOC(C)=O"),
        ("CH3CH2NH2", "CCN"),
        ("CH3CH2Cl", "CCCl"),
        ("CH3OCH3", "COC"),
        # A counted CH2 bracket is the chain's own links (review of #2708).
        ("CH3(CH2)2CH3", "CCCC"),
        ("CH3(CH2)3OH", "CCCCO"),
        # An OH or NH2 written mid-chain hangs on the carbon before it, never a link.
        ("CH2OHCH3", "CCO"),
        ("CH2OHCH2OH", "OCCO"),
        ("CH2NH2COOH", "NCC(=O)O"),
        ("CH3-CH2-OH", "CCO"),
        ("HCOOH", "O=CO"),
        ("CH3NHCH3", "CNC"),
        # CHOH is a carbon with its OH, never an aldehyde's CHO (review of #2708).
        ("(CH3)2CHOH", "CC(C)O"),
        ("CH3CHOHCH3", "CC(C)O"),
        ("CH2OHCHOHCH2OH", "OCC(O)CO"),
        ("CH3(CH2)5CH3", "CCCCCCC"),
    ],
)
def test_a_condensed_formula_is_its_molecule(written: str, smiles: str) -> None:
    assert condensed_smiles(written) == smiles


@pytest.mark.parametrize(
    "written",
    [
        "ethanol",  # a name is PubChem's
        "CH4",  # a molecular formula, no chain
        "C6H5OH",  # a ring the grammar does not read
        "H2O",
        "KMnO4",
        "CH3CH2",  # a radical: its hydrogens are not a molecule's
        "CH3CH(CH3",  # an open bracket
        "CH3CH3H",  # a hydrogen after its carbon
    ],
)
def test_anything_else_is_none(written: str) -> None:
    assert condensed_smiles(written) is None


@pytest.mark.asyncio
async def test_a_condensed_formula_is_drawn_without_pubchem() -> None:
    async def in_process(fn: object, *args: object, **_kwargs: object) -> object:
        return fn(*args)  # type: ignore[operator]

    lookup = AsyncMock(return_value=None)
    with (
        patch.object(figure, "read_compound", AsyncMock(return_value="CH3CH2CH2OH")),
        patch.object(figure, "pubchem_structure", lookup),
        patch("app.core.sympy_executor.run_sympy", in_process),
    ):
        fence = await figure.draw_structure(
            "show it in 3D",
            ["Name this compound: CH3CH2CH2OH"],
            Settings(_env_file=None),  # type: ignore[call-arg]
            asked=True,
        )
    assert fence == "```smiles\nCH3CH2CH2OH\nCCCO\n```"
    lookup.assert_not_awaited()
