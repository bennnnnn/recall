"""A question about a written equation: balance it, its K or Q, or the moles it relates."""

from __future__ import annotations

import re
from dataclasses import replace

from app.modules.chemistry.equations import balance_equation
from app.modules.chemistry.extractors.parsing import (
    _N,
    _target,
    asked_quantity,
    stated_amounts,
)
from app.modules.chemistry.extractors.stoichiometry import states_a_yield
from app.modules.chemistry.formula_patterns import CHEMICAL_FORMULA, EQUATION_RE, FORMULA_END
from app.modules.chemistry.schemas import ChemistryIntent
from app.modules.chemistry.solvers.half_reaction import is_single_redox_change
from app.modules.chemistry.species import counts_in_mass_action, parse_reaction

_ACIDIC = re.compile(r"\b(?:acidic|in acid|an?\s+acid)\b", re.IGNORECASE)
_BASIC = re.compile(r"\b(?:basic|alkaline|in base|an?\s+base)\b", re.IGNORECASE)
# An ask to balance an equation: "balance" (misspelt "balence", "ballance" still) or its
# coefficients. "Tell me your coefficients" asks it as "balance it" does: the gate and the
# reader below took the singular alone, and a lesson's "Try Fe + O2 -> Fe2O3 and tell me your
# coefficients" got no key, so a right "4 3 2?" was answered "No" (live chat, 2026-12-09).
_BALANCE = re.compile(r"\bbal+[ae]nc(?:e[ds]?|ing)\b", re.IGNORECASE)
_COEFFICIENTS = r"coefficients?"
BALANCE_ASK = re.compile(rf"\b(?:bal+[ae]nce[ds]?|{_COEFFICIENTS})\b", re.IGNORECASE)
_BALANCE_REQUEST = re.compile(
    rf"\b(?:bal+[ae]nce[ds]?|{_COEFFICIENTS}|half[- ]reactions?)\b", re.IGNORECASE
)
# What the coefficients are used for instead of asked: "Using the coefficients of 2H2 + O2 ->
# 2H2O, how many moles of H2O form from 4.0 mol H2?" asks an amount, "use the coefficients as
# exponents" a K (review of #2976).
_ANOTHER_ASK = re.compile(
    r"\b(?:moles?|mol|grams?|mass|limiting|yield|Kc|Kp|Qc|equilibrium\s+constant|"
    r"reaction\s+quotient|how\s+(?:many|much))\b",
    re.IGNORECASE,
)
_COEFFICIENT_WORD = re.compile(rf"\b{_COEFFICIENTS}\b", re.I)
_COEFFICIENT_TARGET = re.compile(
    r"(?i:\b(?:what(?:\s+is)?|which|find|calculate|determine|give|state|report|tell\s+me)\s+"
    r"(?:the\s+)?coefficient\s+(?:of|for|before|in\s+front\s+of)\s+)"
    rf"({CHEMICAL_FORMULA}){FORMULA_END}"
)

_COORDINATED_SPECIES = re.compile(
    r"(?i:\s*(?:,|and|or)\s+(?:(?:of|for)\s+)?)"
    rf"{CHEMICAL_FORMULA}{FORMULA_END}"
)


# "Balance it", "balances": the verb, an ask on its own. So is the balanced equation asked for
# ("give the balanced equation for burning 2 moles of methane", review of #3109). Anywhere else
# "balancing" and "the balanced equation" say how the equation is used: an ask only when
# nothing else is ("After balancing H2 + O2 -> H2O, how many moles of O2…" asks the moles;
# review of #3106).
_BALANCE_VERB = re.compile(
    r"\bbal+[ae]nc(?:e|es)\b"
    r"|\b(?:give|write|what\s+is|what's|whats|find|state|show|provide|tell\s+me)\s+"
    r"(?:me\s+|us\s+)?(?:the\s+|a\s+)?(?:fully\s+)?bal+[ae]nced\b",
    re.IGNORECASE,
)


def asks_the_balance(text: str) -> bool:
    """ "Balance it", or the balanced equation or its coefficients asked for and nothing else
    worked out with them.

    "For the balanced equation 2 H2 + O2 -> 2 H2O, how many moles of O2 are required for
    0.600 mol H2?" asks the moles: "balanced" says the equation is, and balancing it again
    answered nothing asked (QA, 2026-12-17).
    """
    if _BALANCE_VERB.search(text):
        return True
    named = _BALANCE.search(text) or _COEFFICIENT_WORD.search(text)
    return named is not None and not _ANOTHER_ASK.search(text)


def extract_equations(text: str) -> ChemistryIntent | None:
    match = EQUATION_RE.search(text)
    if match is None or re.search(r"\bnuclear\b", text, re.IGNORECASE):
        return None
    equation = match.group(1).strip()
    ask = f"{text[: match.start(1)]} {text[match.end(1) :]}"
    coefficient = _COEFFICIENT_TARGET.search(ask)
    if (
        coefficient is not None
        and len(_COEFFICIENT_WORD.findall(ask)) == 1
        and _COORDINATED_SPECIES.match(ask, coefficient.end()) is None
        and not _ANOTHER_ASK.search(ask)
    ):
        return _half_reaction(text, equation) or ChemistryIntent(
            kind="equations", chemistry_op="balance", equation=equation, target=coefficient[1]
        )
    if re.search(r"\b(?:is|are|check|verify)\b[^?]{0,80}\bbalanced\b", text, re.IGNORECASE):
        return ChemistryIntent(
            kind="equations", chemistry_op="balance", equation=equation, target="check"
        )
    half = _half_reaction(text, equation)
    if half is not None:
        return half
    if asks_the_balance(text):
        return ChemistryIntent(kind="equations", chemistry_op="balance", equation=equation)
    if re.search(r"\b(?:Kc|equilibrium constant|reaction quotient|Qc)\b", text, re.IGNORECASE):
        concentrations = {
            species: float(value)
            for species, value in re.findall(
                rf"\[({CHEMICAL_FORMULA})\]\s*=\s*({_N})\s*(?:M|mol/L)?",
                text,
                re.IGNORECASE,
            )
        }
        balanced = balance_equation(equation)

        normalized: dict[str, float] = {}
        if balanced.balanced:
            for species in (*balanced.reactants, *balanced.products):
                if not counts_in_mass_action(species):
                    continue
                value = concentrations.get(species)
                if value is None and "(" in species:
                    value = concentrations.get(species[: species.rfind("(")])
                if value is None:
                    normalized = {}
                    break
                normalized[species] = value
        if normalized:
            op = (
                "reaction_quotient"
                if re.search(r"\b(?:reaction quotient|Qc)\b", text, re.IGNORECASE)
                else "equilibrium_constant"
            )
            return ChemistryIntent(
                kind="equilibrium", chemistry_op=op, equation=equation, species=normalized
            )
    if _asks_a_ratio(text):
        amounts = stated_amounts(text, "mol")
        target = _target(text, equation)
        balanced = balance_equation(equation)
        if target and target not in balanced.products:
            # A reactant asked from another species' moles: the ratio chain answers it.
            return _moles_of_reactant(text, equation, target, amounts)
        if target and "limiting" in text.lower() and len(amounts) >= 2:
            return ChemistryIntent(
                kind="stoichiometry",
                chemistry_op="limiting_reagent",
                equation=equation,
                target=target,
                species=amounts,
            )
        reactants = balanced.reactants
        known = {formula: amount for formula, amount in amounts.items() if formula in reactants}
        if (
            target
            and len(known) == 1
            and not re.search(
                r"\b(?:grams?|molecules|particles|atoms|liters?|litres?)\b",
                text,
                re.IGNORECASE,
            )
        ):
            return ChemistryIntent(
                kind="stoichiometry",
                chemistry_op="stoichiometry",
                equation=equation,
                target=target,
                species=known,
            )
    return None


_RATIO_ASK = re.compile(
    r"\b(?:how much|how many|moles? of|limiting reagent|stoichiometr)\b", re.IGNORECASE
)


def _asks_a_ratio(text: str) -> bool:
    """An amount the equation's ratio answers. A stated yield is the mass chain's to take
    (``extract_mass_chain``): read here, the ratio's theoretical amount was checked, "2 mol of
    H2 react with a 75% yield" 2.0 mol of H2O for 1.5 (review of #3131)."""
    return _asks_amount(text) and bool(_RATIO_ASK.search(text)) and not states_a_yield(text)


def _moles_of_reactant(
    text: str, equation: str, target: str, amounts: dict[str, float]
) -> ChemistryIntent | None:
    """ "How many moles of O2 are needed to burn 3.0 mol of CH4?": one other species' moles."""
    known = {formula: amount for formula, amount in amounts.items() if formula != target}
    if (
        len(known) != 1
        or len(amounts) != 1
        or re.search(
            r"\b(?:grams?|molecules|particles|atoms|liters?|litres?)\b", text, re.IGNORECASE
        )
    ):
        return None
    return ChemistryIntent(
        kind="stoichiometry",
        chemistry_op="mass_stoichiometry",
        equation=equation,
        target=target,
        species=known,
        units={"known": "mol", "find": "mol"},
    )


# "How much heat is released when 3.0 mol of H2 burns?" names a mole amount but asks for an
# energy: the mole ratio answers a different question.
_OTHER_ASK = re.compile(
    r"\b(?:how\s+much|what|find|calculate|determine)\s+(?:is\s+)?(?:the\s+)?"
    r"(?:heat|energy|enthalpy|work|temperature|pressure|volume|concentration|molarity|time)\b"
    r"|\bhow\s+(?:long|hot|fast)\b",
    re.IGNORECASE,
)


def _asks_amount(text: str) -> bool:
    """The question asks for an amount a mole ratio gives, not a heat or a volume."""
    if _OTHER_ASK.search(text):
        return False
    asked = asked_quantity(text)
    return asked is None or asked.unit in {None, "mol"}


def _half_reaction(text: str, equation: str) -> ChemistryIntent | None:
    """One written pair plus an acidic or basic medium. Anything wider stays unread."""
    if _BALANCE_REQUEST.search(text) is None:
        return None
    acidic = _ACIDIC.search(text) is not None
    basic = _BASIC.search(text) is not None
    if acidic == basic:
        return None
    reaction = parse_reaction(equation)
    if reaction is None or len(reaction.reactants) != 1 or len(reaction.products) != 1:
        return None
    # Water, H+, and OH- may be the pair itself (O2 -> H2O, H+ -> H2). Electrons
    # already written belong to the ordinary balancer.
    if any(term.species.electron for term in (*reaction.reactants, *reaction.products)):
        return None
    left = replace(reaction.reactants[0].species, phase=None)
    right = replace(reaction.products[0].species, phase=None)
    # A pair whose oxidation numbers do not change is an ordinary balance.
    if is_single_redox_change(left, right) is False:
        return None
    return ChemistryIntent(
        kind="equations",
        chemistry_op="half_reaction",
        equation=equation,
        target="acidic" if acidic else "basic",
    )
