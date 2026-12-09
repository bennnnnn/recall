# ruff: noqa: RUF001 -- iOS types a curly apostrophe in "what is" contracted.
"""What is left of one named reactant, read only from a clean question (``excess_left``).

"For N2 + 3H2 -> 2NH3, you start with 42.0 g of N2 and 9.0 g of H2 and produce 20.0 g of NH3.
How much H2 is left over?" The limiting reagent decides what reacts; the rest of the reactant
asked is left, none of the limiting one. The answer assumes the reaction ran to completion, so
the reader takes a question only when nothing in it can say otherwise. It reads by what it
allows, never by the words it blocks (review of #2953): once the written equation, the stated
amounts, a plain "and produce 20.0 g of NH3", "to form NH3", a limiting-reagent ask and the
one leftover ask are taken out, every word left must be a setup word ("react", "are mixed",
"you start with", "a sample of", "the reaction goes to completion"). "but only a quarter of
the H2 is consumed", "Then 2.0 g more H2 is added", "react for 5 minutes", "If the H2 were
doubled", a second ask, a reversible arrow or an equilibrium leave a word that is none, and
the question declines: the model answers it unchecked, which costs a check, where a misread
one would cost a wrong checked value.

The leftover ask is one sentence: a head, the unit (grams or moles), the reactant, perhaps
"excess O2", and a verb saying it is left, ending the sentence ("how much H2 is left over?",
"find the mass of excess O2 remaining.", "how many moles of Al remain after the reaction?").
Every reactant's amount is stated once, all in grams or all in moles.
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
# it is left, the sentence ending there. The words are the one list the chemistry gate reads.
_LEFT_ASK = re.compile(
    rf"\b(?P<head>{_HEADS})\s+(?:the\s+)?(?:(?P<unit>moles?|mol|amount|grams?|g|mass)\s+)?"
    rf"(?:of\s+)?(?:the\s+)?(?:(?:{LEFT_OVER.pattern})\s+)?"
    rf"(?P<species>{CHEMICAL_FORMULA}){FORMULA_END}"
    r"\s+(?:(?:is|are|was|were|will|would|should)\s+)?(?:be\s+)?(?:still\s+)?(?:in\s+)?"
    rf"(?:{LEFT_OVER.pattern})(?:\s+unreacted)?"
    r"(?:\s+(?:after|at\s+the\s+end\s+of)\s+the\s+reaction"
    r"(?:\s+(?:is\s+)?(?:complete|completed|finished|over))?)?"
    r"(?:\s*,?\s*in\s+(?P<tail>moles?|mol|grams?|g))?"
    r"\s*(?:[?.!]|$)",
    re.IGNORECASE,
)
_MOLES = {"mole", "moles", "mol", "amount"}
# A reaction that runs both ways stops short of completion.
_REVERSIBLE = re.compile(r"⇌|⇄|↔|⟷|<=+>|<-+>")
# What a question may say besides its amounts and its ask, word by word: the setup.
_SETUP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "combined",
        "completion",
        "for",
        "go",
        "goes",
        "is",
        "mixed",
        "of",
        "react",
        "reacted",
        "reacts",
        "reaction",
        "sample",
        "start",
        "the",
        "to",
        "together",
        "with",
        "you",
    }
)
# A product's amount said plainly, with the verb that makes it: "and produce 20.0 g of NH3".
_MADE_BEFORE = re.compile(
    r"(?:\band\s+)?\b(?:produce|produces|form|forms|make|makes|give|gives)\s+$", re.IGNORECASE
)
# A product told by name only: "react to form NH3".
_TO_FORM = re.compile(
    rf"\bto\s+(?:form|produce|make|give)\s+(?:the\s+)?({CHEMICAL_FORMULA}){FORMULA_END}",
    re.IGNORECASE,
)
# The limiting reagent asked beside the leftover, which the answer names.
_LIMITING_ASK = re.compile(
    r"\b(?:which|what)(?:\s+is|['’]s)?\s+(?:the\s+)?limiting\s+(?:reagent|reactant)\b"
    r"|\bwhich\s+(?:reagent|reactant)\s+is\s+(?:the\s+)?limiting(?:\s+(?:reagent|reactant))?\b",
    re.IGNORECASE,
)
_WORD = re.compile(r"[^\s,.;:?!()]+")


def extract_excess_left(text: str) -> ChemistryIntent | None:
    written = EQUATION_RE.search(text)
    if written is None or not LEFT_OVER.search(text) or _REVERSIBLE.search(written.group(0)):
        return None
    equation = written.group(1).strip()
    balanced = balance_equation(equation)
    if not balanced.balanced or len(balanced.reactants) < 2:
        return None
    outside = f"{text[: written.start()]} {text[written.end() :]}"
    matches = {unit: amount_matches(outside, unit) for unit in ("g", "mol")}
    named = [match.group(2) for found in matches.values() for match in found]
    if len(named) != len(set(named)):
        return None  # "…and 1.0 g of H2 remains": which amount is taken is not read
    asks = [match for sentence in sentences(outside) if (match := _LEFT_ASK.search(sentence))]
    if len(asks) != 1 or asks[0]["species"] not in balanced.reactants:
        return None
    ask = asks[0]
    if not _only_setup(outside, ask, matches, frozenset(balanced.products)):
        return None
    for known, found in matches.items():
        reactants = {
            m.group(2): float(m.group(1)) for m in found if m.group(2) in balanced.reactants
        }
        if set(reactants) != set(balanced.reactants):
            continue
        other = "mol" if known == "g" else "g"
        if any(m.group(2) in balanced.reactants for m in matches[other]):
            return None
        find = _unit_asked(ask)
        if find is None:
            return None
        return ChemistryIntent(
            kind="stoichiometry",
            chemistry_op="excess_left",
            equation=equation,
            target=ask["species"],
            species=reactants,
            units={"known": known, "find": find or known},
        )
    return None


def _only_setup(
    text: str,
    ask: re.Match[str],
    matches: dict[str, list[re.Match[str]]],
    products: frozenset[str],
) -> bool:
    """Every word of ``text`` but its amounts, its ask and what the answer names is a setup
    word. A product's amount goes only with the verb that makes it, plainly."""
    spans: list[tuple[int, int]] = []
    for found in matches.values():
        for match in found:
            if match.group(2) not in products:
                spans.append(match.span())
                continue
            made = _MADE_BEFORE.search(text[: match.start()])
            if made is None:
                return False  # "…and 10.0 g of CO2 is produced": how far it went
            spans.append((made.start(), match.end()))
    spans += [m.span() for m in _TO_FORM.finditer(text) if m.group(1) in products]
    spans += [m.span() for m in _LIMITING_ASK.finditer(text)]
    rest = text.replace(ask.group(0), " ", 1)
    for start, end in sorted(spans, reverse=True):
        if text[start:end] in rest:
            rest = rest.replace(text[start:end], " ", 1)
    return all(word.lower() in _SETUP_WORDS for word in _WORD.findall(rest))


def _unit_asked(ask: re.Match[str]) -> str | None:
    """The unit asked ("g" or "mol"); "" for the amounts' own ("how much"); None when the ask
    names two, or none it may be answered in."""
    words = {word.lower() for word in (ask["unit"], ask["tail"]) if word}
    units = {"mol" if word in _MOLES else "g" for word in words}
    if len(units) > 1:
        return None
    if units:
        return units.pop()
    head = ask["head"].lower()
    if "how many" in head:
        return "mol"  # "how many H2 remain" counts moles
    return "" if "how much" in head else None
