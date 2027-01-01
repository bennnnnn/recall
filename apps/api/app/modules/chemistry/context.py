"""Chemistry turn preparation: deterministic solve first, PubChem second."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, replace

from redis.asyncio import Redis

from app.core.config import Settings
from app.core.sympy_executor import run_sympy
from app.gateways import pubchem_gateway
from app.modules.chemistry.block import (
    VerifiedChemistry,
    checked_chemistry,
    verified_iupac,
    verified_structure,
)
from app.modules.chemistry.compound_lookup import PUBCHEM_BUDGET_SECONDS, compound_by_name
from app.modules.chemistry.elements import BY_NAME, BY_NUMBER, BY_SYMBOL, Element
from app.modules.chemistry.equations import balance_equation, format_balanced
from app.modules.chemistry.extract import extract_chemistry_intent
from app.modules.chemistry.extractors.atom_particles import asks_more_particles
from app.modules.chemistry.extractors.stoichiometry import states_a_yield
from app.modules.chemistry.formula_patterns import EQUATION_RE
from app.modules.chemistry.input_text import read_chemistry_text
from app.modules.chemistry.request import extract_compound_name, is_chemistry_question
from app.modules.chemistry.schemas import ChemistryIntent
from app.modules.chemistry.smiles import MAX_SMILES_LENGTH, compute_descriptors
from app.services.solving import ImpossibleProblemError
from app.services.stem.question_parts import ONE_PART_NOTE, asks_more_parts
from app.services.stem.workout import SELF_CHECK_PROMPT_RULE, WORKOUT_PROMPT_RULE

logger = logging.getLogger(__name__)


_DESCRIPTOR_CUE = re.compile(
    r"\b(?:logp|log\s*p|tpsa|polar\s+surface\s+area|drug[-\s]?likeness|"
    r"hydrogen\s+bond|h[-\s]?bond|lipinski|ro5|bioavailability)\b",
    re.IGNORECASE,
)
_ELEMENT_CUE = re.compile(
    r"\b(?:atomic\s+(?:mass(?:es)?|numbers?|weights?)|electronegativit(?:y|ies)|"
    r"periodic\s+table|elements?|"
    r"electron\s+configuration|oxidation\s+states?|valence\s+electrons?)\b",
    re.IGNORECASE,
)
# Asks to see a named compound: its structure is drawn from PubChem, not written.
_SEE_STRUCTURE = re.compile(
    r"\b(?:structures?|draw|show|picture|diagram|skeletal|look\s+like|molecule\s+of)\b",
    re.IGNORECASE,
)
_IUPAC_SMILES = re.compile(r"\bIUPAC name\b[\s\S]{0,40}\bSMILES\s+(\S+)", re.IGNORECASE)
_STOICH_CUE = re.compile(
    r"\b(?:how\s+much|how\s+many|amount\s+of|moles\s+of|grams?\s+of|limiting\s+reagent)\b",
    re.IGNORECASE,
)
# Either spelling of a name ("aluminium", "aluminum"): the one table, ``elements.BY_NAME``.
_ELEMENT_BY_NAME: dict[str, Element] = {name: BY_SYMBOL[symbol] for name, symbol in BY_NAME.items()}
# "carbon dioxide", "sodium chloride", "hydrogen bond": the element word names a compound or a
# bond, not the element.
_COMPOUND_FOLLOWERS = frozenset(
    {
        "oxide",
        "dioxide",
        "monoxide",
        "trioxide",
        "peroxide",
        "hydroxide",
        "chloride",
        "bromide",
        "iodide",
        "fluoride",
        "sulfide",
        "sulphide",
        "sulfate",
        "sulphate",
        "nitrate",
        "nitrite",
        "carbonate",
        "phosphate",
        "cyanide",
        "acid",
        "bond",
        "bonds",
        "bonding",
        "hydride",
    }
)
_WORD = re.compile(r"[A-Za-z]+")
_ATOMIC_NUMBER = re.compile(
    r"\b(?:atomic\s+number|element(?:\s+number)?)\s*(?:=|of|is)?\s*(\d{1,3})\b", re.IGNORECASE
)
# A bare symbol counts only where a symbol is being asked about ("mass of Fe", "symbol Cs"),
# never as a stray capital: the pronoun "I", "In group 1", "As a student". A digit after it
# ("of H2O") means a formula, not the element.
_SYMBOL_AFTER_CUE = re.compile(r"\b(?i:of|for|symbol|element)\s+([A-Z][a-z]?)(?![A-Za-z0-9])")
_MAX_ELEMENTS = 3
# Lexically valid SMILES only, so a sentence's words never reach RDKit.
_SMILES_TOKEN = re.compile(r"^(?:Cl|Br|[BCNOPSFI]|[bcnops]|\[[^\]\s]+\]|[=#$/\\()@+\-.%:]|\d)+$")
_MIN_SMILES_TOKEN = 3
_MAX_DESCRIPTOR_CANDIDATES = 8


def _stoichiometry_ratio_hint(content: str) -> str | None:
    """Preserve the useful verified ratio when a numeric amount is missing."""
    equation_match = EQUATION_RE.search(content)
    if equation_match is None or _STOICH_CUE.search(content) is None:
        return None
    equation = equation_match.group(1).strip()
    try:
        result = balance_equation(equation)
    except Exception:
        logger.info("stoichiometry ratio hint failed", exc_info=True)
        return None
    if not result.balanced:
        return None
    balanced = format_balanced(result)
    # A stated yield the chain could not take (``stoichiometry.extract_mass_chain``): the
    # amounts are there, and the reply applies the yield (review of #2957). "Multiply by it"
    # was wrong for a reactant needed, which the yield divides.
    why = (
        "The question states a yield: the fraction of the theoretical amount of product "
        "that actually forms."
        if states_a_yield(content)
        else "No numerical yield is verified because the question does not supply a "
        "complete amount and target pair."
    )
    return (
        "[Verified stoichiometry]\n"
        f"Balanced equation: {balanced}\n"
        f"Use mole ratios from the balanced coefficients. {why}"
    )


def _descriptor_block(smiles: str) -> str | None:
    try:
        desc = compute_descriptors(smiles)
    except Exception as exc:
        # Its size and the error's class: a traceback quotes the SMILES.
        logger.info("descriptor context failed: %s chars=%d", type(exc).__name__, len(smiles))
        return None
    if desc.error is not None:
        return None
    return (
        f"[Verified molecular descriptors for {desc.smiles}]\n"
        f"MW: {desc.molecular_weight} g/mol\n"
        f"LogP: {desc.log_p or 0.0}\n"
        f"TPSA: {desc.tpsa}\n"
        f"H-bond donors: {desc.h_bond_donors}\n"
        f"H-bond acceptors: {desc.h_bond_acceptors}\n"
        f"Rotatable bonds: {desc.rotatable_bonds}\n"
        f"Rings: {desc.ring_count}\n"
        "Use these values verbatim in your answer."
    )


def _smiles_candidates(content: str) -> list[str]:
    """Tokens that read as SMILES, in order; a plain word never qualifies."""
    tokens: list[str] = []
    for raw in content.split():
        token = raw.strip("?!,;'\"").rstrip(".")
        if _MIN_SMILES_TOKEN <= len(token) <= MAX_SMILES_LENGTH and _SMILES_TOKEN.match(token):
            tokens.append(token)
        if len(tokens) == _MAX_DESCRIPTOR_CANDIDATES:
            break
    return tokens


def _descriptor_context(content: str) -> str | None:
    if _DESCRIPTOR_CUE.search(content) is None:
        return None
    for smiles in _smiles_candidates(content):
        block = _descriptor_block(smiles)
        if block is not None:
            return block
    return None


def _named_elements(content: str) -> list[Element]:
    """Every element the question names, by whole word, atomic number, or asked-about symbol."""
    found: dict[int, Element] = {}
    words = list(_WORD.finditer(content))
    for index, match in enumerate(words):
        element = _ELEMENT_BY_NAME.get(match.group(0).lower())
        if element is None:
            continue
        if index + 1 < len(words):
            following = words[index + 1]
            between = content[match.end() : following.start()]
            if between.isspace() and following.group(0).lower() in _COMPOUND_FOLLOWERS:
                continue
        found.setdefault(element.number, element)
    for number in _ATOMIC_NUMBER.finditer(content):
        element = BY_NUMBER.get(int(number.group(1)))
        if element is not None:
            found.setdefault(element.number, element)
    for symbol in _SYMBOL_AFTER_CUE.finditer(content):
        element = BY_SYMBOL.get(symbol.group(1))
        if element is not None:
            found.setdefault(element.number, element)
    return list(found.values())[:_MAX_ELEMENTS]


def _element_block(element: Element) -> list[str]:
    lines = [f"[Verified element data for {element.name}]", f"Atomic mass: {element.mass} g/mol"]
    if element.group is not None:
        lines.append(f"Group: {element.group}")
    lines.append(f"Period: {element.period}")
    lines.append(f"Atomic number: {element.number}")
    lines.append(f"Electron configuration: {element.configuration}")
    if element.electronegativity is not None:
        lines.append(f"Electronegativity: {element.electronegativity}")
    if element.oxidation_states:
        states = ", ".join(f"{state:+d}" for state in element.oxidation_states)
        lines.append(f"Common oxidation states: {states}")
    if element.mass_is_isotope:
        lines.append("Mass note: mass number of a long-lived isotope")
    return lines


def _element_context(content: str) -> str | None:
    if _ELEMENT_CUE.search(content) is None:
        return None
    elements = _named_elements(content)
    if not elements:
        return None
    lines: list[str] = []
    for element in elements:
        if lines:
            lines.append("")
        lines.extend(_element_block(element))
    lines.append("Use these values verbatim in your answer.")
    return "\n".join(lines)


def unverified_chemistry_note() -> str:
    return (
        "Chemistry note: a chemistry calculation was detected, but no complete "
        "verified result is available. Do not claim verification or invent the "
        "missing value. Do not emit answer, smiles, or chem_scene fences.\n\n"
        f"For a calculation: {WORKOUT_PROMPT_RULE} {SELF_CHECK_PROMPT_RULE}"
    )


def no_answer_chemistry_note(reason: str) -> str:
    """A question that names something no chemistry has (``ImpossibleProblemError``): the
    reply says why and works nothing out. Told only that nothing verified, the model called
    NaCl3 "sodium trichloride" and gave it 112 g/mol, then 129 (live round, 2026-11-14)."""
    return (
        f"Chemistry note: the question as written has no answer. {reason} Say so plainly in "
        "the reply's first line, as a fact about the question, and work out no value for it: "
        "no Given, Solution or Answer, and no ```worked block. Ask which they meant when one "
        "is likely, such as a subscript or a charge typed by mistake. Do not emit answer, "
        "smiles, or chem_scene fences."
    )


def drop_unverified_chemistry_note(content: str) -> str:
    """Keep the chemistry decline in the prompt. Do not paste it under the answer."""
    note = unverified_chemistry_note()
    if note not in content:
        return content
    without = content.replace(f"\n\n{note}", "")
    without = without.replace(note, "")
    return without.rstrip()


@dataclass(frozen=True)
class _LocalReading:
    """What the pool read of a chemistry turn, before any lookup."""

    intent: ChemistryIntent | None
    solved: VerifiedChemistry | None = None
    # Balancing, descriptors or element data, when nothing verified.
    context: str | None = None
    # Why the question has no answer as written (``ImpossibleProblemError``).
    impossible: str | None = None
    # The compound to look up when nothing local answers.
    lookup: str | None = None


def _solve_locally(content: str) -> _LocalReading:
    """The CPU-bound part of a chemistry turn: read the question, solve it, or build
    local context (balancing, RDKit descriptors). Runs in the SymPy pool, where a
    pathological question is stopped at the solve timeout instead of holding the
    event loop and every other request on it."""
    intent = extract_chemistry_intent(content)
    if intent is not None:
        try:
            solved = checked_chemistry(intent)
        except ImpossibleProblemError as found:
            return _LocalReading(intent, impossible=str(found))
        if solved is not None:
            return _LocalReading(intent, solved)
    for local_context in (
        _stoichiometry_ratio_hint(content),
        _descriptor_context(content),
        _element_context(content),
    ):
        if local_context is not None:
            return _LocalReading(intent, context=local_context)
    return _LocalReading(intent)


def _read_locally(content: str) -> _LocalReading:
    """``_solve_locally``, and the compound to look up when nothing local answers. The gate
    is a pure reading of the text and is read here, in the pool, never on the event loop."""
    reading = _solve_locally(content)
    if reading.intent is None and reading.solved is None and reading.context is None:
        lookup = (
            extract_compound_name(content, whole_target=bool(_SEE_STRUCTURE.search(content)))
            if is_chemistry_question(content)
            else None
        )
        if lookup is None and _SEE_STRUCTURE.search(content) and extract_compound_name(content):
            # Only the figure reader sees every target and presentation constraint.
            return replace(
                reading,
                context=(
                    "The app handles molecular drawings. Do not duplicate them in text. "
                    "Keep the explanation to the requested structures and comparisons. "
                    "If a name is ambiguous, state which structure you mean."
                ),
            )
        return replace(reading, lookup=lookup)
    return reading


def warm_chemistry_solve() -> None:
    """One real local solve, so a worker's first chemistry question pays no imports."""
    _read_locally("How many moles are in 36 g of H2O?")


async def build_chemistry_augmentation(
    content: str,
    settings: Settings,
    redis: Redis | None = None,
) -> tuple[str | None, VerifiedChemistry | None, bool, bool]:
    """Return prompt context, a typed solve, whether that solve declined, and whether the
    question has no answer as written.

    The third value is true only when a verification was attempted and nothing
    verified replaced it. A PubChem record or element table is context, so it
    stays false. The fourth is true when the question names something no chemistry
    has (NaCl3): the reply works nothing out (``SubjectAugmentation.unanswerable``).
    """
    content = read_chemistry_text(content)
    iupac_smiles = _iupac_smiles(content)
    if iupac_smiles is not None:
        try:
            name = await asyncio.wait_for(
                pubchem_gateway.lookup_iupac_name(iupac_smiles, redis=redis), PUBCHEM_BUDGET_SECONDS
            )
        except TimeoutError:
            logger.info("PubChem IUPAC lookup timed out")
            name = None
        if not name:
            return (
                "[Chemistry note]\n"
                "No verified IUPAC name was returned for that SMILES. "
                "Do not invent an IUPAC name.",
                None,
                True,
                False,
            )
        verified = verified_iupac(iupac_smiles, name)
        return verified.prompt_text, verified, False, False
    try:
        reading = await run_sympy(
            _read_locally, content, timeout=settings.stem_solve_timeout_seconds
        )
    except TimeoutError:
        logger.warning("chemistry solve timed out after %ss", settings.stem_solve_timeout_seconds)
        return unverified_chemistry_note(), None, True, False
    except Exception:
        logger.warning("chemistry solve failed", exc_info=True)
        return unverified_chemistry_note(), None, True, False
    solved = reading.solved
    if solved is not None:
        answer = solved.result.answer
        if asks_more_parts(content, answer) or asks_more_particles(content, answer):
            return f"{solved.prompt_text}\n{ONE_PART_NOTE}", solved, False, False
        return solved.prompt_text, solved, False, False
    if reading.impossible is not None:
        return no_answer_chemistry_note(reading.impossible), None, True, True
    if reading.context is not None:
        return reading.context, None, False, False

    if reading.intent is not None:
        return unverified_chemistry_note(), None, True, False
    name = reading.lookup
    if name is None:
        return None, None, False, False
    compound = await compound_by_name(name, redis=redis)
    if compound is None:
        return unverified_chemistry_note(), None, True, False
    if _SEE_STRUCTURE.search(content):
        verified = verified_structure(
            name, compound.smiles, compound.molecular_formula, compound.molecular_weight
        )
        return verified.prompt_text, verified, False, False
    lines = [
        f"[Chemistry context for {name}]",
        f"Canonical SMILES: {compound.smiles}",
        f"Molecular formula: {compound.molecular_formula}",
        f"Molecular weight: {compound.molecular_weight:.2f} g/mol",
        f"PubChem CID: {compound.cid}",
        "Use the SMILES above verbatim in a ```smiles fence if you show the structure.",
    ]
    if _DESCRIPTOR_CUE.search(content) is not None:
        descriptors = await _descriptors_off_loop(compound.smiles, settings)
        if descriptors is not None:
            lines.extend(["", descriptors])
    return "\n".join(lines), None, False, False


async def _descriptors_off_loop(smiles: str, settings: Settings) -> str | None:
    """``_descriptor_block`` in the pool: RDKit's import and its descriptors never run on
    the event loop. A pool that gives up leaves the context without them."""
    try:
        return await run_sympy(
            _descriptor_block, smiles, timeout=settings.stem_solve_timeout_seconds
        )
    except Exception as exc:
        logger.info("descriptor context not read (%s)", type(exc).__name__)
        return None


def _iupac_smiles(content: str) -> str | None:
    match = _IUPAC_SMILES.search(content)
    if match is None:
        return None
    token = match.group(1).rstrip("?.!,")
    return token or None


__all__ = [
    "build_chemistry_augmentation",
    "extract_compound_name",
    "is_chemistry_question",
]
