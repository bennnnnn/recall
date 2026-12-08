"""Multi-step stoichiometry: grams, solution volumes or gas volumes through a balanced equation."""

from __future__ import annotations

import re
from functools import lru_cache

from app.modules.chemistry.extractors.parsing import (
    _N,
    LEFT_OVER,
    AskedQuantity,
    _equation,
    _target,
    amounts_stated,
    asked_quantity,
    sentences,
    stated_amounts,
)
from app.modules.chemistry.formula import parse_formula
from app.modules.chemistry.formula_patterns import CHEMICAL_FORMULA, EQUATION_RE, FORMULA_END
from app.modules.chemistry.quantity import to_atm, to_kelvin, to_liters
from app.modules.chemistry.schemas import ChemistryIntent

_HOW_MUCH = re.compile(r"\bhow\s+(?:many|much)\b", re.IGNORECASE)
# Units a chain answers in; None is the unit the amount is given in.
_ANSWERED_UNITS = frozenset({None, "g", "mol", "L", "particles"})


def extract_mass_chain(text: str) -> ChemistryIntent | None:
    equation = _equation(text)
    limiting = re.search(r"\blimiting\b", text, re.IGNORECASE) is not None
    asked = _amount_ask(text)
    if equation is None or (asked is None and not limiting):
        return None
    target = _target(text, equation)
    if target is None:
        return None
    if limiting:
        return _limiting_chain(text, equation, target)
    # The answer is in the unit the question head asks for. A head that names only the
    # substance ("how much H2O from 4 g of H2") asks in the unit the amount is given in.
    find_unit = None if asked is None else asked.unit
    grams = _gram_amounts(text)
    two_reactants = _limiting_from_masses(equation, target, grams)
    if two_reactants is not None:
        return two_reactants
    if target in grams:
        # The amount asked is the amount stated: no ratio to apply.
        return None
    if len(grams) == 1:
        return ChemistryIntent(
            kind="stoichiometry",
            chemistry_op="mass_stoichiometry",
            equation=equation,
            target=target,
            species=grams,
            units={"known": "g", "find": find_unit or "g"},
        )
    solution = re.search(
        rf"({_N})\s*L\s+of\s+({_N})\s*M\s+({CHEMICAL_FORMULA}){FORMULA_END}",
        text,
        re.IGNORECASE,
    )
    if solution:
        return ChemistryIntent(
            kind="stoichiometry",
            chemistry_op="solution_stoichiometry",
            equation=equation,
            target=target,
            species={solution.group(3): float(solution.group(1))},
            params={"molarity": float(solution.group(2))},
            units={"known": "solution", "find": find_unit or "mol"},
        )
    gas = re.search(
        rf"({_N})\s*(mL|L)\s+of\s+({CHEMICAL_FORMULA}){FORMULA_END}\s+at\s+"
        rf"({_N})\s*(kPa|Pa|mmHg|torr|atm|bar)\s+and\s+({_N})\s*(°C|K)\b",
        text,
    )
    if gas:
        return ChemistryIntent(
            kind="stoichiometry",
            chemistry_op="gas_stoichiometry",
            equation=equation,
            target=target,
            species={gas.group(3): to_liters(float(gas.group(1)), gas.group(2))},
            params={
                "pressure": to_atm(float(gas.group(4)), gas.group(5)),
                "temperature": to_kelvin(float(gas.group(6)), gas.group(7)),
            },
            units={"known": "L", "find": find_unit or "L"},
        )
    counted = _one_amount(
        text,
        rf"({_N})\s*mol(?:e|es)?(?:\s+of)?\s+({CHEMICAL_FORMULA}){FORMULA_END}",
    )
    if counted is not None:
        amount, formula = counted
        return _chain(equation, target, formula, amount, "mol", find_unit or "mol")
    counted = _one_amount(
        text,
        rf"({_N})\s*(?:molecules|particles|atoms)(?:\s+of)?\s+"
        rf"({CHEMICAL_FORMULA}){FORMULA_END}",
    )
    if counted is not None:
        amount, formula = counted
        return _chain(equation, target, formula, amount, "particles", find_unit or "mol")
    return None


@lru_cache(maxsize=128)
def _how_many(species: str) -> re.Pattern[str]:
    """ "how many H2O", compiled once per species rather than on every question."""
    return re.compile(rf"\bhow\s+many\s+{re.escape(species)}\b", re.IGNORECASE)


def _amount_ask(text: str) -> AskedQuantity | None:
    """The head that asks an amount: "how much H2O", "what mass of H2O", "find the moles of
    O2". No head, no verified answer: "what is H2O" asks nothing a ratio gives.

    The unit is one a chain answers in. Atoms are an element's alone ("atoms of O2" are
    twice its molecules), and "how many H2O" counts moles. Any other unit (mL, kg, two units
    at once) declines rather than take a default.
    """
    asked = asked_quantity(text)
    if asked is None or (asked.unit is None and not _HOW_MUCH.search(text)):
        return None
    if asked.unit == "atoms":
        single = asked.species is not None and parse_formula(asked.species) == {asked.species: 1}
        return AskedQuantity("particles", asked.species) if single else None
    if asked.unit is None and asked.species is not None:
        if _how_many(asked.species).search(text):
            return AskedQuantity("mol", asked.species)
    return asked if asked.unit in _ANSWERED_UNITS else None


def _limiting_chain(text: str, equation: str, target: str) -> ChemistryIntent | None:
    """A limiting-reagent question: its answer is always a yield in grams."""
    amounts = _gram_amounts(text)
    if len(amounts) >= 2:
        return ChemistryIntent(
            kind="stoichiometry",
            chemistry_op="limiting_mass",
            equation=equation,
            target=target,
            species=amounts,
            units={"known": "g"},
        )
    volumes = re.findall(
        rf"({CHEMICAL_FORMULA})\s*=\s*({_N})\s*L\s*\(\s*({_N})\s*M\s*\)",
        text,
        re.IGNORECASE,
    )
    if len(volumes) >= 2:
        return ChemistryIntent(
            kind="stoichiometry",
            chemistry_op="limiting_solution",
            equation=equation,
            target=target,
            species={formula: float(volume) for formula, volume, _molarity in volumes},
            params={formula: float(molarity) for formula, _volume, molarity in volumes},
        )
    return None


def _one_amount(text: str, pattern: str) -> tuple[float, str] | None:
    matches = re.findall(pattern, text, re.IGNORECASE)
    if len(matches) != 1:
        return None
    amount, formula = matches[0]
    return float(amount), formula


def _chain(
    equation: str,
    target: str,
    formula: str,
    amount: float,
    known: str,
    find: str,
) -> ChemistryIntent:
    return ChemistryIntent(
        kind="stoichiometry",
        chemistry_op="mass_stoichiometry",
        equation=equation,
        target=target,
        species={formula: amount},
        units={"known": known, "find": find},
    )


def _gram_amounts(text: str) -> dict[str, float]:
    return stated_amounts(text, "g")


def _limiting_from_masses(
    equation: str, target: str, grams: dict[str, float]
) -> ChemistryIntent | None:
    """Two or more reactant masses and a product asked: the limiting reagent decides it.

    "How many grams of H2O form from 4.0 g of H2 and 40.0 g of O2?" Every reactant's mass is
    stated, so the product comes from whichever runs out first.
    """
    from app.modules.chemistry.equations import balance_equation

    if len(grams) < 2:
        return None
    balanced = balance_equation(equation)
    if (
        not balanced.balanced
        or target not in balanced.products
        or set(grams) != set(balanced.reactants)
    ):
        return None
    return ChemistryIntent(
        kind="stoichiometry",
        chemistry_op="limiting_mass",
        equation=equation,
        target=target,
        species=grams,
        units={"known": "g"},
    )


YIELD_ASK = re.compile(r"\b(?:percent(?:age)?|%)\s+yield\b", re.IGNORECASE)
_EXCESS = re.compile(r"\b(?:excess|plenty\s+of|enough)\b", re.IGNORECASE)


def extract_reaction_yield(text: str) -> ChemistryIntent | None:
    """Percent yield when the theoretical yield comes from a written reaction.

    "In CaCO3 → CaO + CO2, heating 50.0 g of CaCO3 gave 25.0 g of CaO. Percent yield?" One
    reactant's mass gives the theoretical mass of the one product weighed. A reaction with a
    second reactant reads only when the question says that one is in excess.
    """
    from app.modules.chemistry.equations import balance_equation

    equation = _equation(text)
    if equation is None or not YIELD_ASK.search(text):
        return None
    if re.search(r"\btheoretical\s+yield\s+(?:is|was|=|of)\s*\d", text, re.IGNORECASE):
        return None
    balanced = balance_equation(equation)
    grams = _gram_amounts(text)
    if not balanced.balanced or len(grams) != 2:
        return None
    reactants = [formula for formula in grams if formula in balanced.reactants]
    products = [formula for formula in grams if formula in balanced.products]
    if len(reactants) != 1 or len(products) != 1:
        return None
    if len(balanced.reactants) > 1 and not _EXCESS.search(text):
        return None
    known, product = reactants[0], products[0]
    return ChemistryIntent(
        kind="stoichiometry",
        chemistry_op="reaction_percent_yield",
        equation=equation,
        target=product,
        species={known: grams[known]},
        params={"actual": grams[product]},
    )


# The leftover asked: a head, the unit, and a reactant the leftover word is said of, before it
# ("what mass of excess O2") or after it ("how much H2 is left over", "O2 are in excess").
# The words are the one list the chemistry gate reads too (``LEFT_OVER``).
_LEFT_WORD = LEFT_OVER.pattern
_LEFT_ASK = re.compile(
    r"\b(?P<head>how\s+(?:many|much)|what(?:\s+is|\s+are|'s)?|find|calculate|determine|compute)"
    r"\s+(?:the\s+)?(?:(?P<unit>moles?|mol|amount|grams?|g|mass)\s+)?(?:of\s+)?(?:the\s+)?"
    rf"(?P<before>{_LEFT_WORD}\s+(?:of\s+)?(?:the\s+)?)?"
    rf"(?P<species>{CHEMICAL_FORMULA}){FORMULA_END}"
    r"(?P<after>\s+(?:(?:is|are|was|were|will|would|should|does|do)\s+)?(?:be\s+)?(?:still\s+)?"
    rf"(?:in\s+)?{_LEFT_WORD})?",
    re.IGNORECASE,
)
_HEAD_UNITS = {"mole": "mol", "moles": "mol", "mol": "mol", "amount": "mol"}
# "How much O2 is left over, in moles?": the unit asked after the substance.
_UNIT_TAIL = re.compile(r"\bin\s+(?P<unit>moles?|mol|grams?|g)\b", re.IGNORECASE)
# A unit the leftover is not answered in (mL, kg, molecules): the ask declines.
_OTHER_UNIT = re.compile(
    r"(?<![A-Za-z])(?:(?-i:mL|L|kg|mg)|(?:milli|centi)?lit(?:er|re)s?|kilograms?|milligrams?|"
    r"volume|molecules|particles|atoms|ounces?|oz|pounds?|lbs?|cups?)(?![A-Za-z])",
    re.IGNORECASE,
)
# Each thing a question asks: two heads ("how much water forms and how much O2 remains") are
# two asks. "What is the limiting reagent" is answered beside the leftover, so it is none.
_ASK_HEAD = re.compile(
    r"\b(?:how\s+(?:many|much)|what|find|calculate|determine|compute)\b"
    r"(?!(?:\s+is|\s+are|'s)?(?:\s+the)?\s+limiting)",
    re.IGNORECASE,
)


def extract_excess_left(text: str) -> ChemistryIntent | None:
    """What is left of one named reactant, every reactant's amount stated.

    "For N2 + 3H2 -> 2NH3, you start with 42.0 g of N2 and 9.0 g of H2 and produce 20.0 g of
    NH3. How much H2 is left over?" The limiting reagent decides what reacts; the rest of the
    reactant asked is left, none of the limiting one. A product's stated mass (an actual
    yield) is not needed. The answer is in grams or moles, as asked; "how much" asks in the
    unit the amounts are given in. A question that asks anything else too, a reactant named
    only in a condition ("if O2 is in excess, what mass of water forms?") and a formula
    stated twice decline.
    """
    from app.modules.chemistry.equations import balance_equation

    equation = _equation(text)
    if equation is None or not LEFT_OVER.search(text):
        return None
    balanced = balance_equation(equation)
    if not balanced.balanced or len(balanced.reactants) < 2:
        return None
    asked = _left_ask(EQUATION_RE.sub(" ", text), frozenset(balanced.reactants))
    if asked is None:
        return None
    reactant, find = asked
    stated = {unit: amounts_stated(text, unit) for unit in ("g", "mol")}
    named = [name for amounts in stated.values() for name, _value in amounts]
    if len(named) != len(set(named)):
        # "…and 1.0 g of H2 remains": which of the two is the amount taken is not read.
        return None
    for known, amounts in stated.items():
        reactants = {name: value for name, value in amounts if name in balanced.reactants}
        if set(reactants) != set(balanced.reactants):
            continue
        # Any other amount is a product's (an actual yield): not needed. A substance the
        # equation lacks declines.
        if not set(named) - set(reactants) <= set(balanced.products):
            return None
        return ChemistryIntent(
            kind="stoichiometry",
            chemistry_op="excess_left",
            equation=equation,
            target=reactant,
            species=reactants,
            units={"known": known, "find": find or known},
        )
    return None


def _left_ask(text: str, reactants: frozenset[str]) -> tuple[str, str | None] | None:
    """The reactant whose leftover the question's one ask is, and the unit asked (None: the
    unit the amounts are given in), from the question with its equation taken out."""
    if len(_ASK_HEAD.findall(text)) != 1:
        return None
    for sentence in sentences(text):
        match = _LEFT_ASK.search(sentence)
        if match is None:
            continue
        if match["species"] not in reactants or not (match["before"] or match["after"]):
            return None
        if _OTHER_UNIT.search(sentence):
            return None
        units = {_unit(word) for word in (match["unit"], _tail_unit(sentence)) if word}
        if len(units) > 1:
            return None
        if units:
            return match["species"], units.pop()
        if match["head"].lower().startswith("how many"):
            return match["species"], "mol"  # "how many H2 remain" counts moles
        if match["head"].lower().startswith("how much"):
            return match["species"], None
        return None
    return None


def _unit(word: str) -> str:
    return _HEAD_UNITS.get(word.lower(), "g")


def _tail_unit(sentence: str) -> str | None:
    tail = _UNIT_TAIL.search(sentence)
    return None if tail is None else tail["unit"]
