"""The structure of the compound a chemistry question is about, drawn without being asked.

The owner (2026-11-15): a student need not ask to see a molecule; when its structure helps
teach the question, it is drawn. "Show me the structure of caffeine" is the solve's
(``block.verified_structure``); this is every other question about one molecular compound
("What is ibuprofen?", "Why does ethanol dissolve in water?", "the molar mass of glucose").

One short structured call names the compound, exactly as the user wrote it, or nothing. The
name must be in the user's words; PubChem gives its structure, RDKit holds it to one valid
molecule, and the server draws it under the reply (``chat.figure_turn``). A salt, a
mixture, a lone atom, no read, or no record: nothing is drawn, and the reply stands.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field

from app.core.aio import gather_or_cancel
from app.core.config import Settings
from app.models.routing_lanes import ROUTING

# The structure PubChem gives a name; a miss or an outage draws nothing.
from app.modules.chemistry.compound_lookup import structure_by_name as pubchem_structure
from app.modules.chemistry.condensed import condensed_smiles, may_be_condensed
from app.services.solving import VerifiedSolveBlock
from app.services.stem.figure_read_message import figure_read_message
from app.services.text.text_normalize import collapse_ws

logger = logging.getLogger(__name__)

_MAX_TOKENS = 60
_MAX_CHARS = 1200
# A molecule with fewer atoms other than hydrogen is one letter on the screen ("C", "O").
_MIN_HEAVY_ATOMS = 2

_PROMPT = (
    "The user did not ask for a picture. Name the one compound this chemistry question is "
    "about when a drawing of its structure helps a student: a molecule with bonds to draw, "
    "such as an organic compound, a drug, a sugar, an acid like acetic acid, or a covalent "
    "molecule like carbon dioxide. Copy the words the user writes for it, exactly "
    '("ibuprofen", "acetic acid"): a formula only when the user writes one ("C2H5OH"), '
    "never a name or formula of your own.\n"
    'Give "" when the question names no compound or several, a reaction or equation, only '
    "an element, an ion or an atom, a salt such as sodium chloride, a mixture or a "
    "solution's strength (pH, molarity, dilution), a gas law, or a lab or safety question. "
    "A question about one named molecular compound, its uses, properties, mass or how it "
    "works, names it: when in doubt, name it.\n"
    'Examples: "How does paracetamol work?" -> {"name": "paracetamol"}; "Is glycerol '
    'soluble in water?" -> {"name": "glycerol"}; "What is the molar mass of sucrose?" -> '
    '{"name": "sucrose"}; "What is the pH of 0.2 M NaOH?" -> {"name": ""}; "Balance '
    'Fe + O2 -> Fe2O3" -> {"name": ""}.\n'
    'Return JSON: {"name": "..."}'
)


# A message that asks to see a compound: one it names ("Draw the structure of
# 2,3-dimethylbutane", chemistry round, 2026-12-02) or the one the chat is about ("can u show
# me a picture" after the mass of KClO3 needed): its one compound is drawn, a salt as its
# ions and water as H-O-H, never a compound the question does not name (QA round,
# 2026-11-22: "I couldn't draw this molecule." on 15 of 18 such requests).
_ASKED_PROMPT = (
    'The user asks to see a picture of a compound: the one the last message names ("Draw '
    'the structure of 2-methylpentane"), or, when it names none ("draw it", "show me '
    'its structure"), the one the most recent earlier question that names one is about. '
    "Name it so its "
    "structure can be drawn: a molecule, an acid, a salt or water. Copy the words the user "
    'writes for it, exactly ("acetic acid", "kclo3", "NaOH"): one name or one formula, never '
    "both, and never a name or formula of your own.\n"
    'Give "" when the messages name no compound, only an element or an atom, or several '
    "compounds none of which they are mainly about (a reaction between them), and when the "
    "picture asked is of something made from a compound (a product, an isomer, a conjugate "
    'acid or base), not the compound itself: "Draw the product when ethanol is oxidised" '
    '-> {"name": ""}.\n'
    'Examples: "Draw the structure of 2,3-dimethylpentane." -> {"name": '
    '"2,3-dimethylpentane"}; "show ethanol in 3D" -> {"name": "ethanol"}; earlier "What is '
    'the molar mass of glucose, C6H12O6?", last "show me its structure" -> {"name": '
    '"glucose"}; earlier "Name this compound: CH3CH2CH2OH", last "show it in 3D" -> '
    '{"name": "CH3CH2CH2OH"}; "how many grams of kclo3 do i need to make 3.2 g of o2?" -> {"name": '
    '"kclo3"}; "what is the pH of 0.01 M HCl?" -> {"name": "HCl"}; "Balance Fe + O2 -> '
    'Fe2O3" -> {"name": ""}.\n'
    "Only when asked to draw two specific structures for comparison, give both names "
    "exactly as written in the latest message, in order, as name and second. Never infer "
    "a second compound from a reaction, a synonym, or a previous question. "
    'For an animation of the equation or regrouping of atoms, return {"scene":"balance"}. '
    "For a molecular shape or Lewis structure of a single molecule, return "
    '{"scene":"vsepr","name":"..."} with the exact name or formula in the question. '
    "Never use these for apparatus, mixing, a reaction mechanism or a graph. "
    'Otherwise return JSON: {"name": "...", "second": ""}'
)
# The most ions a salt's picture shows: CuSO4·5H2O is its ions and five waters.
_MAX_PARTS = 8


class CompoundRead(BaseModel):
    scene: Literal["balance", "vsepr"] | None = None
    name: str = Field(default="", max_length=80)
    second: str = Field(default="", max_length=80)


def written_by_user(name: str, texts: Sequence[str]) -> bool:
    """The name is in the user's own words, as a whole word or phrase."""
    wanted = collapse_ws(name).casefold()
    if not wanted:
        return False
    # A hydrate's parts are no compound of their own: "CuSO4" is not written in
    # "CuSO4·5H2O" or "CuSO4.H2O" (review), though "NaOH." ending a sentence is.
    pattern = re.compile(rf"(?<![\w·•-])(?<!\w\.){re.escape(wanted)}(?![\w·•-]|\.\w)")
    return any(pattern.search(collapse_ws(text).casefold()) for text in texts)


async def read_compound(
    settings: Settings, question: str, earlier: Sequence[str], *, asked: bool = False
) -> str | tuple[str, str] | CompoundRead | None:
    """The compound or pair as written. Only an explicit request can draw a pair.
    ``asked``: the
    message asks to see a picture of it."""
    from app.core.redis import get_redis_client
    from app.gateways.structured_completion import complete_structured
    from app.services import quota as quota_service

    try:
        if await quota_service.global_spend_exceeded(get_redis_client(), settings):
            return None
        read = await complete_structured(
            settings=settings,
            model_alias=ROUTING.compound_read,
            messages=[
                {"role": "system", "content": _ASKED_PROMPT if asked else _PROMPT},
                {
                    "role": "user",
                    "content": figure_read_message(question, earlier, question_chars=_MAX_CHARS),
                },
            ],
            schema=CompoundRead,
            max_tokens=_MAX_TOKENS,
            timeout_seconds=settings.figure_read_timeout_seconds,
            allow_fallback=False,
            quiet_timeout=True,
        )
    except Exception as exc:  # A read is a hint: any failure draws nothing.
        logger.info("compound read failed (%s)", type(exc).__name__)
        return None
    if asked and read is not None and read.scene and not read.second:
        return read
    name = collapse_ws(read.name) if read is not None else ""
    second = collapse_ws(read.second) if read is not None and asked else ""
    if second:
        return (name, second) if name and name.casefold() != second.casefold() else None
    return name or None


def structure_fence(smiles: str, name: str, asked: bool = False) -> str | None:
    """The ```smiles fence of one valid molecule, captioned with its name; None for a salt,
    a mixture, a lone atom or a structure RDKit cannot read. Runs in the SymPy pool.

    ``asked``: the message asks to see it, so a salt is drawn as its ions (potassium
    chlorate as K+ and ClO3-), and a molecule of one atom besides its hydrogens with them
    (water as H-O-H, never a bare "O"); a lone atom or ion is still none."""
    from rdkit import Chem

    from app.modules.chemistry.smiles import drawing_smiles

    if not smiles or ("." in smiles and not asked):
        return None
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None:
        return None
    if not asked:
        if molecule.GetNumHeavyAtoms() < _MIN_HEAVY_ATOMS:
            return None
        return f"```smiles\n{name}\n{drawing_smiles(smiles)}\n```"
    pieces = smiles.split(".")
    # An element's own molecule (H2) has no atom besides hydrogen: never drawn (review).
    if (
        len(pieces) > _MAX_PARTS
        or molecule.GetNumHeavyAtoms() < 1
        or Chem.AddHs(molecule).GetNumAtoms() < _MIN_HEAVY_ATOMS
    ):
        return None
    shown: list[str] = []
    for piece in pieces:
        part = Chem.MolFromSmiles(piece)
        if part is None:
            return None
        if part.GetNumHeavyAtoms() < _MIN_HEAVY_ATOMS:
            shown.append(Chem.MolToSmiles(Chem.AddHs(part)))
        elif any(atom.GetIsAromatic() for atom in part.GetAtoms()):
            shown.append(drawing_smiles(piece))
        else:
            # As PubChem writes it: RDKit's own spelling of chlorate is Cl2+ with three O-.
            shown.append(piece)
    return f"```smiles\n{name}\n{'.'.join(shown)}\n```"


def salt_name(written: str) -> str | None:
    """The school name of a salt the user wrote as its formula, in any case ("kclo3" is
    potassium chlorate): PubChem knows salts by name, not by formula."""
    from app.modules.chemistry.lowercase_formulas import lowercase_substance
    from app.modules.chemistry.nomenclature import salt_from_formula

    formula = written.strip()
    salt = salt_from_formula(formula)
    if salt is None and formula.islower():
        reading = lowercase_substance(formula)
        salt = salt_from_formula(reading) if reading else None
    return salt.name if salt is not None else None


async def draw_structure(
    question: str, earlier: Sequence[str], settings: Settings, *, asked: bool = False
) -> str | None:
    """The fence of the structure that helps teach the question, or, ``asked``, of the
    compound the message asks to see a picture of; None."""
    if not (settings.chemistry_enabled and settings.figure_read_enabled):
        return None
    if not (asked or settings.teaching_figures_enabled):
        return None
    if not question.strip():
        return None
    name = await read_compound(settings, question, earlier, asked=asked)
    if isinstance(name, CompoundRead):
        from app.core.readings import read_off_loop

        scene = await read_off_loop(
            _scene_fence, question, name, timeout=settings.stem_solve_timeout_seconds
        )
        # "Draw its Lewis structure" after ammonia, or ethanol's, which has no single centre to
        # draw a shape round: its structure.
        said = [question, *earlier]
        if scene is not None or not name.name or not written_by_user(name.name, said):
            return scene
        return await _structure(name.name, settings, asked)
    if isinstance(name, tuple):
        if not asked or not all(written_by_user(item, [question]) for item in name):
            return None
        pair = await gather_or_cancel(*(_structure(item, settings, True) for item in name))
        return "\n\n".join(f for f in pair if f) if all(pair) else None
    if name is None or not written_by_user(name, [question, *earlier]):
        return None
    return await _structure(name, settings, asked)


def _scene_fence(question: str, read: CompoundRead) -> str | None:
    """The model selects a view. The current message alone supplies its data."""
    from app.modules.chemistry.formula_patterns import EQUATION_RE
    from app.modules.chemistry.input_text import read_chemistry_text
    from app.modules.chemistry.scene import balance_scene, vsepr_scene
    from app.modules.chemistry.schemas.scene import ChemistryScene, dump_scene
    from app.modules.chemistry.species_words import substance_mentions

    scene: ChemistryScene | None
    if read.scene == "balance":
        # "2H₂ + O₂ → 2H₂O", as the app writes it, reads as the typed digits do.
        equations = list(EQUATION_RE.finditer(read_chemistry_text(question)))
        if len(equations) != 1:
            return None
        scene = balance_scene(equations[0][1].strip())
    elif read.scene == "vsepr" and written_by_user(read.name, [question]):
        mentions = substance_mentions(read.name)
        if not mentions or len(mentions) != 1:
            return None
        scene = vsepr_scene(mentions[0].formula)
    else:
        return None
    if scene is None:
        return None
    return f"```chem_scene\n{json.dumps(dump_scene(scene), ensure_ascii=False)}\n```"


async def _structure(name: str, settings: Settings, asked: bool) -> str | None:
    from app.core import sympy_executor

    # A condensed formula is read as written (CH3CH2CH2OH); PubChem knows it by no name.
    smiles = await _condensed(name, settings) or await pubchem_structure(name)
    if smiles is None and asked and (named := salt_name(name)) is not None:
        name, smiles = named, await pubchem_structure(named)
    if smiles is None:
        return None
    try:
        return await sympy_executor.run_sympy(
            structure_fence, smiles, name, asked, timeout=settings.stem_solve_timeout_seconds
        )
    except Exception as exc:  # A failed check draws nothing; the reply stands.
        logger.info("structure not drawn (%s)", type(exc).__name__)
        return None


async def _condensed(name: str, settings: Settings) -> str | None:
    """The molecule a condensed formula writes, read in the SymPy pool (RDKit); None."""
    from app.core import sympy_executor

    if not may_be_condensed(name):
        return None
    try:
        return await sympy_executor.run_sympy(
            condensed_smiles, name, timeout=settings.stem_solve_timeout_seconds
        )
    except Exception as exc:  # A failed read draws nothing from it.
        logger.info("condensed formula not read (%s)", type(exc).__name__)
        return None


def holds_a_structure(text: str) -> bool:
    """The reply already draws a molecule: no second one is added."""
    return any(f"```{lang}" in text for lang in ("smiles", "chemistry", "molecule3d", "chem_scene"))


def solve_drew_a_structure(verified: VerifiedSolveBlock | None) -> bool:
    """The turn's solve drew the compound already ("show me the structure of caffeine")."""
    result = getattr(verified, "result", None)
    return bool(getattr(result, "structure_smiles", ""))
