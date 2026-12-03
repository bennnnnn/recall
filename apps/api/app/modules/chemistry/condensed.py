"""A condensed structural formula read as the molecule it writes: CH3CH2CH2OH is propan-1-ol.

A student writes an organic compound the way the textbook does, one carbon after another
with its hydrogens ("CH3CH(OH)CH3", "CH2=CHCH3", "CH3COOCH2CH3"), and PubChem knows no such
name: "show it in 3D" after "Name CH3CH2CH2OH" drew nothing (chemistry round, 2026-12-02).
The formula is read as a chain: each carbon with the hydrogens written on it, a bracketed
group on the carbon before it ("CH(CH3)", "(CH3)3C" on the carbon after), "=" and "#" or
"≡" for a double or triple bond, and the carbonyls a chain writes in line: "CO" between two
carbons is a ketone's C=O, "CHO" an aldehyde's, "COOH" an acid's, "COO" an ester's.

The reading is held to what was written: each atom carries exactly the hydrogens written on
it (in brackets, so RDKit adds none), and RDKit must accept the molecule with every atom's
bonds filled. A bracket of CH2 counted n times is the chain n links long (CH3(CH2)3CH3 is
pentane), any other counted bracket that many branches ((CH3)3C), and an OH, NH2 or halogen
hangs on the atom before it (CH2OHCH3 is ethanol). Anything else
("C6H5OH", a ring, a charge, an atom the grammar does not know) is None, never a guess.
"""

from __future__ import annotations

import re

# One piece of a chain, longest first: a carbonyl written in line, a carbon with its
# hydrogens, a heteroatom with its hydrogens, a halogen, a bond, a bracket and its count.
_PART = re.compile(
    r"COOH|COO|CHO(?!H)|CO(?![a-zH])|CH3|CH2|CH|C(?![a-z])|OH|O|NH2|NH|N|Cl|Br|F|I"
    r"|=|#|≡|\(|\)\d*|H"
)
_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
# Each in-line piece: its atom, the hydrogens written on it, and what it carries in line
# (a carbonyl's =O, an acid's OH). Every atom is written with its hydrogens in brackets, so
# RDKit adds none: an atom whose bonds and written hydrogens do not fill it is refused.
_PIECES: dict[str, tuple[str, int, str]] = {
    "CH3": ("C", 3, ""),
    "CH2": ("C", 2, ""),
    "CH": ("C", 1, ""),
    "C": ("C", 0, ""),
    "CO": ("C", 0, "(=[O])"),
    "CHO": ("C", 1, "(=[O])"),
    "COOH": ("C", 0, "(=[O])[OH]"),
    "COO": ("C", 0, "(=[O])[O]"),
    "OH": ("O", 1, ""),
    "O": ("O", 0, ""),
    "NH2": ("N", 2, ""),
    "NH": ("N", 1, ""),
    "N": ("N", 0, ""),
    "Cl": ("Cl", 0, ""),
    "Br": ("Br", 0, ""),
    "F": ("F", 0, ""),
    "I": ("I", 0, ""),
}
# A piece that ends where it is written: hung on the atom before it, never a link.
_ENDS = frozenset({"OH", "NH2", "Cl", "Br", "F", "I"})
# A bracket of this link counted n times is the chain n links long: CH3(CH2)3CH3 is pentane.
_LINK = "CH2"
# The most branches one carbon carries; the most links a counted CH2 bracket makes.
_MOST_BRANCHES = 4
_MOST_LINKS = 30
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


def _atom(part: str, hydrogens: int = 0) -> str:
    element, own, carried = _PIECES[part]
    count = own + hydrogens
    shown = f"H{count}" if count > 1 else "H" if count else ""
    return f"[{element}{shown}]{carried}"


def _chain(parts: list[str]) -> str | None:
    """The SMILES of a run of pieces, every atom with its written hydrogens; None if
    unread."""
    out: list[str] = []
    leading: list[str] = []  # groups written before the carbon they are on: (CH3)3C
    hydrogens = 0  # a hydrogen written before its atom: HC≡CH, HCOOH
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
            inner = parts[index + 1 : end]
            group = _chain(inner)
            link = inner == [_LINK] and bool(out)
            if group is None or not 1 <= times <= (_MOST_LINKS if link else _MOST_BRANCHES):
                return None
            if link:
                out.append(group * times)  # the chain's own links, one after another
            elif out:
                out.append(f"({group})" * times)
            else:
                leading.append(f"({group})" * times)
            index = end
        elif part.startswith(")"):
            return None
        elif part == "H":
            if out or leading:
                return None  # a hydrogen is written before its atom, never after
            hydrogens += 1
        elif part in _ENDS and out and out[-1] not in _BONDS.values():
            out.append(f"({_atom(part, hydrogens)})")
            hydrogens = 0
        else:
            out.append(_atom(part, hydrogens) + "".join(leading))
            leading, hydrogens = [], 0
        index += 1
    if leading or hydrogens or not out:
        return None
    return "".join(out)


def _pieces_of(written: str) -> list[str] | None:
    """``written`` split into its pieces, subscripts read and dashes drawn as single bonds
    dropped; None for anything that is no condensed formula ("ethanol")."""
    text = re.sub(r"[\s\-\u2013\u2014]", "", written.strip().translate(_SUBSCRIPTS))
    if not text or len(text) > _MOST_CHARS or "C" not in text:
        return None
    return _split(text)


def may_be_condensed(written: str) -> bool:
    """Whether ``written`` is written in pieces this module reads at all: no name, no word
    ("ethanol" is PubChem's). Cheap, on the event loop, before the pool is asked."""
    return _pieces_of(written) is not None


def condensed_smiles(written: str) -> str | None:
    """The SMILES of a condensed structural formula, held to every atom it writes; None
    for anything else (the module docstring)."""
    from rdkit import Chem

    parts = _pieces_of(written)
    if parts is None:
        return None
    smiles = _chain(parts)
    if smiles is None:
        return None
    molecule = Chem.MolFromSmiles(smiles)
    # An atom its bonds and written hydrogens leave short is a radical: no molecule written.
    if molecule is None or any(atom.GetNumRadicalElectrons() for atom in molecule.GetAtoms()):
        return None
    return str(Chem.MolToSmiles(molecule))
