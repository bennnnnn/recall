# ruff: noqa: RUF001 -- iOS types a curly apostrophe in "what is" contracted.
"""What is left of one named reactant, read only from a clean question (``excess_left``).

"For N2 + 3H2 -> 2NH3, you start with 42.0 g of N2 and 9.0 g of H2 and produce 20.0 g of NH3.
How much H2 is left over?" The limiting reagent decides what reacts; the rest of the reactant
asked is left, none of the limiting one. The answer assumes the reaction ran to completion, so
the reader takes a question only when nothing in it says otherwise or asks anything more:

- every reactant's amount is stated once, all in grams or all in moles;
- the one ask is the reactant named once, with a leftover verb ending its clause ("how much
  H2 is left over?", "find the mass of excess O2 remaining."), in grams or moles;
- no product amount says how far the reaction went ("until 10.0 g of NH3 forms", "stops when
  1.0 mol of H2O has formed", "only 5 g"), and no yield, percent or completion is stated;
- nothing else is asked: no product, mass, amount, yield or second head ("and the mass of NH3
  formed"), and nothing reacts, is needed or is added after the ask.

A product's stated mass with none of that ("and produce 20.0 g of NH3") is not needed. Any
other question declines, and the model answers it unchecked: a declined question costs a
check, a misread one a wrong checked value (review of #2953).
"""

from __future__ import annotations

import re

from app.modules.chemistry.equations import balance_equation
from app.modules.chemistry.extractors.parsing import LEFT_OVER, amount_matches, sentences
from app.modules.chemistry.formula_patterns import CHEMICAL_FORMULA, EQUATION_RE, FORMULA_END
from app.modules.chemistry.schemas import ChemistryIntent

_HOW = r"(?:(?:calculate|find|determine|compute|work\s+out)\s+)?how\s+(?:many|much)"
_WHAT = r"what(?:\s+is|\s+are|['’]s)?"
# A head: "Calculate how much" is one ask, not two.
_HEADS = rf"{_HOW}|{_WHAT}|find|calculate|determine|compute"
# The leftover asked: a head, its unit, the reactant (perhaps "excess O2"), and a verb saying
# it is left, the clause ending there. The words are the one list the chemistry gate reads.
_LEFT_ASK = re.compile(
    rf"\b(?P<head>{_HEADS})\s+(?:the\s+)?(?:(?P<unit>moles?|mol|amount|grams?|g|mass)\s+)?"
    rf"(?:of\s+)?(?:the\s+)?(?:(?:{LEFT_OVER.pattern})\s+)?"
    rf"(?P<species>{CHEMICAL_FORMULA}){FORMULA_END}"
    r"\s+(?:(?:is|are|was|were|will|would|should)\s+)?(?:be\s+)?(?:still\s+)?(?:in\s+)?"
    rf"(?:{LEFT_OVER.pattern})"
    r"(?:\s+(?:after|at\s+the\s+end\s+of)\s+the\s+reaction"
    r"(?:\s+(?:is\s+)?(?:complete|completed|finished|over))?)?"
    r"(?:\s*,?\s*in\s+(?P<tail>moles?|mol|grams?|g))?"
    r"\s*(?:[?.!]|$)",
    re.IGNORECASE,
)
_MOLES = {"mole", "moles", "mol", "amount"}
# Any head at all: "what is the limiting reagent" alone is answered beside the leftover.
_ASK_HEAD = re.compile(
    rf"\b(?:{_HEADS})\b(?!(?:\s+is|\s+are|['’]s)?(?:\s+the)?\s+limiting)", re.IGNORECASE
)
# A unit the leftover is not answered in (mL, kg, molecules).
_OTHER_UNIT = re.compile(
    r"(?<![A-Za-z])(?:(?-i:mL|L|kg|mg)|(?:milli|centi)?lit(?:er|re)s?|kilograms?|milligrams?|"
    r"volume|molecules|particles|atoms|ounces?|oz|pounds?|lbs?|cups?)(?![A-Za-z])",
    re.IGNORECASE,
)
# The reaction did not run to completion, or a yield is in the question.
_NOT_COMPLETE = re.compile(
    r"%|\b(?:yield\w*|percent\w*|partial(?:ly)?|incomplete(?:ly)?|completion|efficien\w*)\b",
    re.IGNORECASE,
)
# What ties a product's amount to how far the reaction went, in its clause before it.
_EXTENT = re.compile(
    r"\b(?:until|till|when|once|after|before|stops?|stopped|halts?|halted|only|just)\b",
    re.IGNORECASE,
)
_CLAUSE = re.compile(r"[,;:?!]|\.(?!\d)")
# A product told by name only: "react to form NH3".
_TO_FORM = re.compile(r"\bto\s+(?:form|produce|make|give|yield)\b", re.IGNORECASE)
# A verb that makes a product, before its stated amount: "and produce 20.0 g of NH3".
_MADE_BEFORE = re.compile(
    r"(?:\b(?:produc\w*|form\w*|makes?|made|gives?|gave|obtain\w*)\s+)$", re.IGNORECASE
)
# Anything else asked or done: an amount, a product, a reaction after the ask.
_ANOTHER_ASK = re.compile(
    r"\b(?:mass(?:es)?|moles?|grams?|amount|volume|theoretical|products?|produc\w*|form\w*|"
    r"made|makes?)\b",
    re.IGNORECASE,
)
_AFTER_ASK = re.compile(r"\b(?:react\w*|need\w*|add\w*|more)\b", re.IGNORECASE)


def extract_excess_left(text: str) -> ChemistryIntent | None:
    written = EQUATION_RE.search(text)
    if written is None or not LEFT_OVER.search(text) or _NOT_COMPLETE.search(text):
        return None
    equation = written.group(1).strip()
    balanced = balance_equation(equation)
    if not balanced.balanced or len(balanced.reactants) < 2:
        return None
    outside = EQUATION_RE.sub(" ", text)
    matches = {unit: amount_matches(outside, unit) for unit in ("g", "mol")}
    named = [match.group(2) for found in matches.values() for match in found]
    if len(named) != len(set(named)):
        return None  # "…and 1.0 g of H2 remains": which amount is taken is not read
    if not set(named) <= set(balanced.reactants) | set(balanced.products):
        return None
    products = [m for found in matches.values() for m in found if m.group(2) in balanced.products]
    if any(_extent_of(outside, match) for match in products):
        return None
    asked = _the_ask(outside, frozenset(balanced.reactants), frozenset(balanced.products))
    if asked is None:
        return None
    reactant, find = asked
    for known, found in matches.items():
        reactants = {
            m.group(2): float(m.group(1)) for m in found if m.group(2) in balanced.reactants
        }
        if set(reactants) != set(balanced.reactants):
            continue
        other = "mol" if known == "g" else "g"
        if any(m.group(2) in balanced.reactants for m in matches[other]):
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


def _extent_of(text: str, amount: re.Match[str]) -> bool:
    """A product's amount told as how far the reaction went: "until 10.0 g of NH3 forms"."""
    clauses = _CLAUSE.split(text[: amount.start()])
    return _EXTENT.search(clauses[-1]) is not None


def _the_ask(
    text: str, reactants: frozenset[str], products: frozenset[str]
) -> tuple[str, str | None] | None:
    """The reactant whose leftover is the question's one ask, and the unit asked (None: the
    unit of the amounts), or None when anything else is asked too."""
    if len(_ASK_HEAD.findall(text)) != 1:
        return None
    found = [match for sentence in sentences(text) if (match := _LEFT_ASK.search(sentence))]
    if len(found) != 1:
        return None
    ask = found[0]
    species = ask["species"]
    sentence = next(s for s in sentences(text) if ask.group(0) in s)
    if species not in reactants or _OTHER_UNIT.search(sentence):
        return None
    before, _, after = text.partition(ask.group(0))
    if _AFTER_ASK.search(after):
        return None  # "…the remaining O2 would react with 1.0 g more H2"
    if not _nothing_else_asked(f"{before} {after}", products):
        return None
    words = {word.lower() for word in (ask["unit"], ask["tail"]) if word}
    units = {"mol" if word in _MOLES else "g" for word in words}
    if len(units) > 1:
        return None
    if units:
        return species, units.pop()
    head = ask["head"].lower()
    if "how many" in head:
        return species, "mol"  # "how many H2 remain" counts moles
    return (species, None) if "how much" in head else None


def _nothing_else_asked(rest: str, products: frozenset[str]) -> bool:
    """The question outside its ask states amounts and asks nothing more: its stated amounts
    (and a product's, with the verb that made it) and "to form NH3" taken out, no product,
    mass, amount or making is left."""
    for unit in ("g", "mol"):
        for match in reversed(amount_matches(rest, unit)):
            start = match.start()
            if match.group(2) in products:
                made = _MADE_BEFORE.search(rest[:start])
                start = made.start() if made else start
            rest = f"{rest[:start]} {rest[match.end() :]}"
    for match in reversed(list(_TO_FORM.finditer(rest))):
        tail = re.match(rf"\s+(?:the\s+)?({CHEMICAL_FORMULA}){FORMULA_END}", rest[match.end() :])
        end = match.end() + (tail.end() if tail and tail.group(1) in products else 0)
        rest = f"{rest[: match.start()]} {rest[end:]}"
    if _ANOTHER_ASK.search(rest):
        return False
    return not any(
        re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", rest) for name in products
    )
