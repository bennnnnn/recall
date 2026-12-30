"""Verified chemistry prompt and direct-reply representation."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import ClassVar, Literal

from app.modules.chemistry.schemas import ChemistryIntent
from app.modules.chemistry.solvers import ChemistryResult, solve_chemistry
from app.modules.chemistry.solvers.display import verified
from app.modules.chemistry.tex import chemistry_tex, group_scientific_divisors
from app.services.solving import ImpossibleProblemError, SolveServiceError, VerifiedSolveBlock
from app.services.stem.workout import (
    WORKOUT_PROMPT_RULE,
    formula_heading,
    math_line,
    method_heading,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class VerifiedChemistry(VerifiedSolveBlock):
    """Chemistry verified result on the same transport math and physics use."""

    subject: Literal["chemistry"] = "chemistry"
    intent: ChemistryIntent
    result: ChemistryResult
    # A chemistry card has its data's significant figures (``sig_figs``), as a textbook
    # writes it, never the two decimal places of physics' and maths' cards.
    card_precision_own: ClassVar[bool] = True

    def _before_rounding(self) -> str | None:
        """A single measured result before rounding to the data's significant figures."""
        answer = self.canonical_answer
        if not answer or answer.count(" = ") != 1:
            return answer
        return self.result.unrounded_value(answer)

    @property
    def answer_for_options(self) -> str | None:
        return self._before_rounding()

    def working_for_card(self, value: str) -> str | None:
        """Use the same calculation as a worked answer, only for its own typeset card."""
        answer = self.canonical_answer
        worked = self._before_rounding()
        if not answer or not worked or worked == answer or self.result.verbatim:
            return None
        if chemistry_tex(answer) != value:
            return None
        tex = chemistry_tex(worked)
        return math_line(tex) if tex else None

    @property
    def prompt_text(self) -> str:
        return self.text


def _bullet_rows(text: str) -> str:
    """One bullet per line. Chemistry rows are text, so the math splitter (which cuts at every
    ``=`` and comma) is not used: it turned ``x = 0.6`` / ``[N2O4] = 0.4`` into fragments."""
    return "\n".join(f"- {line.strip()}" for line in text.splitlines() if line.strip())


def _prompt_text(result: ChemistryResult) -> str:
    given = "\n".join(f"- {item}" for item in result.given)
    substitution = "\n".join(
        _bullet_rows(item if result.verbatim else group_scientific_divisors(item))
        for item in result.substitution
    )
    # A procedure (balancing, a table lookup) has a rule, not an equation: its rows are Steps,
    # under the procedure's name. A law's name heads its equation (``formula_heading``):
    # "Molar mass formula".
    if result.method:
        law, rows = method_heading(result.formula_name), "Steps"
    else:
        law, rows = formula_heading(result.formula_name), "Substitution"
    # A formula with no name has no heading of its own: the layout names none, and its rows
    # keep a plain label for the model to read, never one to show (2026-11-11).
    sections = ("Given", "Required", "Solution", law, rows, "Answer")
    layout = ", ".join(section for section in sections if section)
    law_line = law or "Formula"
    return (
        f"[{result.title}]\n"
        f"Use this visible layout: {layout}. "
        f"{WORKOUT_PROMPT_RULE} "
        "Do not write a prose wall, "
        "do not recalculate, and copy every verified number exactly: its trailing zeros are "
        "significant figures, so never add or drop one.\n"
        f"Given:\n{given}\n"
        f"Required:\n- {result.find}\n"
        f"{law_line}:\n{_bullet_rows(result.formula)}\n"
        f"{rows}:\n{substitution}\n"
        f"Verified answer:\n{_bullet_rows(result.answer)}\n"
        "Use the verified answer verbatim. Do not emit answer, smiles, or chem_scene fences."
    )


def build_verified_chemistry(intent: ChemistryIntent) -> VerifiedChemistry | None:
    try:
        return checked_chemistry(intent)
    except ImpossibleProblemError:
        return None


def checked_chemistry(intent: ChemistryIntent) -> VerifiedChemistry | None:
    """``build_verified_chemistry``, but a question that names something no chemistry has
    (NaCl3, an equation no coefficients balance) raises ``ImpossibleProblemError``: the turn
    tells the model why (``context``)."""
    try:
        result = solve_chemistry(intent)
    except SolveServiceError as exc:
        logger.info(
            "chemistry verification skipped kind=%s op=%s reason=%s",
            intent.kind,
            intent.chemistry_op,
            exc,
        )
        if isinstance(exc, ImpossibleProblemError):
            raise
        return None
    except Exception:
        logger.warning(
            "chemistry verification failed kind=%s op=%s",
            intent.kind,
            intent.chemistry_op,
            exc_info=True,
        )
        return None
    return VerifiedChemistry(
        text=_prompt_text(result),
        intent=intent,
        result=result,
        canonical_answer=result.answer.strip(),
    )


def verified_iupac(smiles: str, iupac_name: str) -> VerifiedChemistry:
    """A PubChem IUPACName that was actually returned. Not a local guess."""
    intent = ChemistryIntent(kind="organic", chemistry_op="iupac_name", formula=smiles)
    result = verified(
        "Verified IUPAC name",
        (smiles,),
        "IUPAC name",
        "PubChem IUPACName",
        "the IUPACName property for this SMILES",
        (iupac_name,),
        iupac_name,
        iupac_name,
        verbatim=True,
    )
    return VerifiedChemistry(
        text=_prompt_text(result),
        intent=intent,
        result=result,
        canonical_answer=result.answer.strip(),
    )


def verified_structure(
    name: str, smiles: str, formula: str, molar_mass: float
) -> VerifiedChemistry:
    """A named compound's structure from PubChem's SMILES; the server draws it, not the model.

    "Show me the structure of caffeine" got the SMILES as context and the model
    wrote it as garbled maths, or wrote one of its own. The structure fence is
    now the solver's, like an answer card: the model only describes it.
    """
    intent = ChemistryIntent(kind="organic", chemistry_op="structure", formula=smiles)
    result = replace(
        verified(
            f"Structure of {name}",
            (name,),
            "structure",
            "PubChem canonical SMILES",
            "the record PubChem returns for this name",
            (),
            "",
            "",
            verbatim=True,
        ),
        structure_smiles=smiles,
    )
    text = (
        f"[Verified structure of {name} (PubChem)]\n"
        f"Molecular formula: {formula}. Molar mass: {molar_mass:.2f} g/mol.\n"
        "Raylem draws the structure under your reply from PubChem's SMILES. Do not write "
        "SMILES, a smiles fence, maths or ASCII art for it. Say in one to three sentences what "
        "the compound is and what the drawing shows (its rings and functional groups)."
    )
    return VerifiedChemistry(text=text, intent=intent, result=result, canonical_answer="")
