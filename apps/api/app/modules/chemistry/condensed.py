"""A condensed structural formula read as the molecule it writes: CH3CH2CH2OH is propan-1-ol.

A student writes an organic compound the way the textbook does, one carbon after another
with its hydrogens ("CH3CH(OH)CH3", "CH2=CHCH3", "CH3COOCH2CH3"), and PubChem knows no such
name: "show it in 3D" after "Name CH3CH2CH2OH" drew nothing (chemistry round, 2026-12-02).
The formula is read as a chain: each carbon with the hydrogens written on it, a bracketed
group on the carbon before it ("CH(CH3)", "(CH3)3C" on the carbon after), "=" and "#" or
"≡" for a double or triple bond, and the carbonyls a chain writes in line: "CO" between two
carbons is a ketone's C=O, "CHO" an aldehyde's, "COOH" an acid's, "COO" an ester's.

The reading is held to what was written: RDKit must accept the molecule, and every atom
the formula writes, hydrogens included, must be in it, no more and no fewer. Anything else
("C6H5OH", a ring, a charge, an atom the grammar does not know) is None, never a guess.
"""

from __future__ import annotations

import re
from collections import Counter

# One piece of a chain, longest first: a carbonyl written in line, a carbon with its
# hydrogens, a heteroatom with its hydrogens, a halogen, a bond, a bracket and its count.
_PART = re.compile(
    r"COOH|COO|CHO|CO(?![a-zH])|CH3|CH2|CH|C(?![a-z])|OH|O|NH2|NH|N|Cl|Br|F|I"
    r"|=|#|≡|\(|\)\d*|H"
)
_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
# The atoms each in-line piece writes, as SMILES and as atoms counted.
_PIECES: dict[str, tuple[str, dict[str, int]]] = {
    "CH3": ("C", {"C": 1, "H": 3}),
    "CH2": ("C", {"C": 1, "H": 2}),
    "CH": ("C", {"C": 1, "H": 1}),
    "C": ("C", {"C": 1}),
    "CO": ("C(=O)", {"C": 1, "O": 1}),
    "CHO": ("C(=O)", {"C": 1, "H": 1, "O": 1}),
    "COOH": ("C(=O)O", {"C": 1, "O": 2, "H": 1}),
    "COO": ("C(=O)O", {"C": 1, "O": 2}),
    "OH": ("O", {"O": 1, "H": 1}),
    "O": ("O", {"O": 1}),
    "NH2": ("N", {"N": 1, "H": 2}),
    "NH": ("N", {"N": 1, "H": 1}),
    "N": ("N", {"N": 1}),
    "Cl": ("Cl", {"Cl": 1}),
    "Br": ("Br", {"Br": 1}),
    "F": ("F", {"F": 1}),
    "I": ("I", {"I": 1}),
    "H": ("", {"H": 1}),
}
_BONDS = {"=": "=", "#": "#", "≡": "#"}
_MOST_CHARS = 60


def _split(text: str) -> list[str] | None:
    parts: list[str] = []
    at = 0
    while at < len(text):
        match = _PART.match(text, at)
        if match is None:
            return None
        parts.append(match.group())
        at = match.end()
    return parts


def _group_end(parts: list[str], start: int) -> int:
    """Where the bracket opened at ``start`` closes (the index of its ")…" part)."""
    depth = 0
    for index in range(start, len(parts)):
        if parts[index] == "(":
            depth += 1
        elif parts[index].startswith(")"):
            depth -= 1
            if depth == 0:
                return index
    return -1


def _chain(parts: list[str], atoms: Counter[str]) -> str | None:
    """The SMILES of a run of pieces, counting the atoms each writes; None if unread."""
    out: list[str] = []
    leading: list[str] = []  # groups written before the carbon they are on: (CH3)3C
    index = 0
    while index < len(parts):
        part = parts[index]
        if part in _BONDS:
            if not out or index + 1 == len(parts):
                return None
            out.append(_BONDS[part])
        elif part == "(":
            end = _group_end(parts, index)
            if end < 0:
                return None
            times = int(parts[end][1:] or "1")
            inner = Counter[str]()
            group = _chain(parts[index + 1 : end], inner)
            if group is None or not 1 <= times <= 4:
                return None
            for _ in range(times):
                atoms.update(inner)
            branches = f"({group})" * times
            if out:
                out.append(branches)
            else:
                leading.append(branches)
            index = end
        elif part.startswith(")"):
            return None
        else:
            smiles, written = _PIECES[part]
            atoms.update(written)
            if part == "H" and out:
                return None  # a hydrogen is written before its carbon (HC≡CH), never after
            if smiles:
                out.append(smiles + "".join(leading))
                leading = []
        index += 1
    if leading or not out:
        return None
    return "".join(out)


def condensed_smiles(written: str) -> str | None:
    """The SMILES of a condensed structural formula, held to every atom it writes; None
    for anything else (the module docstring)."""
    from rdkit import Chem
    from rdkit.Chem.rdMolDescriptors import CalcMolFormula

    text = written.strip().translate(_SUBSCRIPTS).replace(" ", "").replace("\u2013", "")
    if not text or len(text) > _MOST_CHARS or "C" not in text:
        return None
    parts = _split(text)
    if parts is None:
        return None
    atoms: Counter[str] = Counter()
    smiles = _chain(parts, atoms)
    if smiles is None:
        return None
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None:
        return None
    built = Counter(
        {
            element: int(count or 1)
            for element, count in re.findall(r"([A-Z][a-z]?)(\d*)", CalcMolFormula(molecule))
        }
    )
    if built != atoms:
        return None
    return str(Chem.MolToSmiles(molecule))
