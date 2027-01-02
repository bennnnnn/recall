"""Read both directions of n = m/M as one sample, one target and an optional rate.

The givens scanner owns the numbers and units. Only the text outside those spans
can name the requested unit or substance. A formula's digits stay in its name.
The binder fits the measured quantities to the law by dimension, in either order.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from app.modules.chemistry.elements import BY_SYMBOL
from app.modules.chemistry.formula import parse_formula
from app.modules.chemistry.given_units import CHEMISTRY_UNITS
from app.modules.chemistry.laws import MASS_CONVERSIONS
from app.modules.chemistry.nomenclature import salt_from_name
from app.modules.chemistry.questions import asks_several
from app.modules.chemistry.species import split_phase
from app.modules.chemistry.species_facts import (
    NAMED_COMPOUNDS,
    element_symbol,
    is_formula,
    longest_first,
)
from app.modules.chemistry.species_words import substance_mentions
from app.modules.chemistry.stoichiometry import molar_mass
from app.services.law_binding.ask import FIND_VERBS
from app.services.law_binding.fit import Question, value_end
from app.services.law_binding.givens import Given, scan_givens
from app.services.law_binding.units import dimension_of
from app.services.law_binding.words import LABEL_LINK
from app.services.stem.problem_followup import EXPLAIN_RE, asked_unit
from app.services.stem.question_form import REQUEST_OPENER, power_form_span, without_answer_only
from app.services.stem.school_rounding import asked_rounding, nearest_unit
from app.services.text.number_text import bounded_decimal, fold_scientific, number_word_value

_RATE = "gram / mole"
_NUMBER = re.compile(bounded_decimal(40, exponent_digits=2))
# Both the slash and a negative power denote a unit, never another requested amount.
_PER_MOLE = re.compile(
    r"(?<=\d)\s*(?:(kg|mg|g)|(kilo|milli)?grams?)\s*"
    r"(?:(?:/|\bper\b)\s*mol(?:es?)?\b|[·⋅*.]?\s*mol(?:es?)?\s*(?:\^?\s*[-\u2212]\s*1\b|⁻¹))"
)
_PREFIXES = {"kilo": "kg", "milli": "mg", None: "g"}
_LABEL = re.compile(r"\b(?:(?i:molar mass|molecular weight)|M)\b")
# Recognize a complete quantity name before splitting on its internal prepositions.
# The same noun can label a given or request an answer. Only a dimensionally
# matching measurement can take the label, e.g. "a mass of 36 g" vs "mass of 2 mol".
_TARGETS = {
    phrase: law.spec.binding.result[0]
    for law in MASS_CONVERSIONS
    if law.spec.binding is not None
    for phrase in law.spec.binding.asks
}
_QUANTITY = longest_first(_TARGETS)
# The laws own the symbols as well. Case distinguishes mass m from molar mass M.
_SYMBOLS = {
    variable.symbol: variable.dimension
    for law in MASS_CONVERSIONS
    for variable in law.spec.variables
    if variable.dimension
}
_GIVEN_LABEL = re.compile(
    rf"\b(?:(?P<symbol>{longest_first(_SYMBOLS)})|(?P<name>(?i:{_QUANTITY})))\b"
    rf"\s*(?i:of|(?:of (?P<sample>[\w()\[\]· -]{{1,100}}?))?{LABEL_LINK})\s*$"
)
_LAST_CLAUSE = re.compile(r"(?:^|[.?!,;:]|\band\b)\s*(?:then\s+)?(?=[a-z])", re.I)
_PRESENTATION_GROUP = re.compile(r"(?<!\w)\(([^()]*)\)[.!?]*$")
_FORMAT_REQUEST = (
    r"\b(?:round(?:ed)?|give|express|write|report)(?: (?:the|your))?(?: final)?"
    r"(?: answer| result| it)?"
)
# "(3 sig figs)", "(2 d.p.)": the card's precision, said with nothing round it.
_PRECISION_NOTE = re.compile(
    r"\s*\((?:to\s+)?\d\s*(?:s\.?\s?f\.?|sig(?:nificant)?\.?\s*(?:fig(?:ure)?s?|digits?)\.?"
    r"|d\.?\s?p\.?|decimal\s+places?)\s*\)\s*[.?!]*$",
    re.I,
)
_FORMAT_LEAD = re.compile(rf"{_FORMAT_REQUEST}\s*$", re.I)
_FORMAT_PREFIX = re.compile(rf"^{_FORMAT_REQUEST}\s+", re.I)
# "1. Find …", "2) …", "(a) …": the label a worksheet gives the whole question.
_ITEM_LABEL = re.compile(
    r"\s*(?:(?:question|problem|q)\s*\d{1,2}\s*[:.)]|\((?:\d{1,2}|[a-z])\)|(?:\d{1,2}|[a-z])[.)])\s+(?=\S)",
    re.I,
)
# "How do I find …": the same task as "Find …".
_LEAD = re.compile(
    rf"({REQUEST_OPENER}|(?:how\s+(?:do|can|would|should|could)\s+(?:i|you|we)|show\s+me\s+how\s+to)(?=\s+(?:{FIND_VERBS}|convert)))"
    r"\b[,:!]?\s+",
    re.I,
)
# A last sentence that asks nothing of the chemistry: thanks, or the working to be shown.
_CLOSING = re.compile(
    r"(?:please\s+)?(?:(?:show|give|include|write)(?:\s+(?:me|all|your|the|full|of)){0,3}"
    r"\s+(?:work(?:ings?)?|steps?|calculations?)(?:\s+(?:out|please|too)){0,2}"
    r"|explain(?:\s+(?:why|how|(?:your|the)\s+(?:answer|reasoning|steps?|method)))?"
    r"|(?:many\s+)?(?:thanks|thank\s+you|thx|cheers)(?:\s+(?:in\s+advance|so\s+much|a\s+lot))?"
    r"|(?:can\s+(?:you|someone)\s+)?(?:please\s+)?help(?:\s+me)?(?:\s+please)?"
    r"|i['\u2019]?m\s+(?:so\s+|really\s+)?(?:stuck|lost|confused))",
    re.I,
)
# ", showing all working", "step by step", "to the correct number of sig figs" (the card's own
# figures are the data's): the same requests, said at the end of the question.
_SHOWING = re.compile(
    r"(?:,|(?<!\s))\s+(?:showing\s+(?:(?:me|all|your|the|full|of)\s+){0,3}(?:work(?:ings?)?|steps?)"
    r"|(?:show(?:ing)?\s+(?:it\s+)?)?step[\s-]+by[\s-]+step"
    rf"|(?:{_FORMAT_REQUEST}\s+)?(?:(?:to|with|using|in)\s+)?(?:the\s+)?"
    r"(?:correct|proper|appropriate|right)\s+(?:number\s+of\s+)?"
    r"sig(?:nificant)?\.?\s*(?:fig(?:ure)?s?|digits?))\s*[.!?]*$",
    re.I,
)
# Who has the sample, before its measurement: "A chemist weighs out 10.0 g of NaCl." The
# sample is what follows; a word about what it is ("an impure sample weighs") is a condition
# and stays.
_HOLDER = re.compile(
    r"^(?:if\s+)?(?:a|an|the|my|our)\s+(?:lab\s+|chemistry\s+)?"
    r"(?:chemist|student|scientist|technician|teacher|girl|boy|sample|tablet)\s+"
    r"(?:has|have|had|weighs?(?:\s+out)?|weighed(?:\s+out)?|measures?(?:\s+out)?"
    r"|measured(?:\s+out)?|uses?|needs?|takes?|collects?)\s+(?=[-+]?[\d.])"
    # What holds it says nothing of it: "A salt solution contains 5.85 g of NaCl."
    r"|^(?:if\s+)?(?:an?|the)\s+(?:[a-z]+\s+){1,3}contain(?:s|ed)?\s+(?=[-+]?[\d.])"
    r"|^(?:i|you|we)\s+(?:are\s+given|have|weigh(?:ed)?(?:\s+out)?|measured?(?:\s+out)?|need)"
    r"\s+(?=[-+]?[\d.])",
    re.I,
)
_JOIN = re.compile(r"\band\s*$", re.I)
# Coordinated clauses and independent statements assign the same roles.
# A point inside a decimal or a formula does not end a statement.
_CLAUSE_BREAK = re.compile(r"\band\b|[;.!?](?=\s+\S)", re.I)
# Qualifiers belong to the species span. A concentration, mixture or percentage
# still leaves text the reader must account for.
_QUALIFIER = re.compile(r"^(?:pure\s+)?(?:solid|liquid|gaseous)\s+|^pure\s+", re.I)
_STATE_AFTER = re.compile(r"\s+gas$", re.I)
# "Using molar mass, …", "… using the molar mass of NaCl": the method named, with no value.
# So is the table its value comes from, which is the one the solver reads.
_BY_MOLAR_MASS = re.compile(
    r"\b(?:using|with|from|use)\s+(?:(?:the|its|a|their|your)\s+)?(?:(?:atomic|molar)\s+mass(?:es)?"
    r"\s+(?:from|in|on|of)\s+(?:the\s+|a\s+)?(?:periodic\s+table|elements)|periodic\s+table"
    r"|(?:atomic|molar)\s+mass(?:es)?)"
    r"(?=(?:\s+of\s+[\w()\[\]]{1,40}(?:\s+[a-z]+)?(?:\s*\([\w()]{1,40}\))?)?"
    r"\s*(?:$|[,.!?]|(?:to|find|calculate|determine|work|convert|what|how)\b))",
    re.I,
)
_ATOM_FACT = re.compile(
    r"\((?P<substance>\w+) (?:has|contains) (?P<count>[a-z]+|[0-9]{1,4}) "
    r"(?P<element>[a-z]+) atoms? (?:in (?:each|every)|per) molecule\.?\)",
    re.I,
)
# ", 3 sig figs" is the answer's precision.
_ASSIGNED_VALUE = re.compile(
    rf"\s*(?:{LABEL_LINK}|,(?!\s*\d+\s*(?:s\.?\s?f|sig|d\.?\s?p|decimal)))\s*[-+]?(?:\d|\.\d)", re.I
)
_LINK = re.compile(
    rf"\b(?:(?P<quantity>{_QUANTITY})|{FIND_VERBS}|how many|how much|what(?:['\u2019]?s)?|convert|"
    r"(?:would|will|should|could|can|might|must) be|"
    r"please|the|an?|are|is|there|present|does|do|that|this|needed|required|make|"
    r"(?:i|we|you|he|she|they|(?:the )?(?:student|chemist)) (?:have|need)|"
    r"found in|equivalent to|contain(?:s|ed)?|correspond(?:s|ing)?|weigh(?:s|ing)|"
    r"of|from|in|into|to|for|with|given|using|use|if|has|sample|it|its)\b|[.,;:?!=]",
    re.IGNORECASE,
)
_UNITS = {
    "gram": "g",
    "milligram": "mg",
    "kilogram": "kg",
    "mole": "mol",
    "millimole": "mmol",
}


def _normalize_units(text: str) -> str:
    return _PER_MOLE.sub(lambda unit: f" {unit[1] or _PREFIXES[unit[2]]}/mol", text)


def unit_symbol(unit: str) -> str:
    """The symbol of a unit the student spelled out: "kilograms" is written kg."""
    return _UNITS.get(CHEMISTRY_UNITS.expression(unit) or "", unit)


def _measurements(text: str) -> list[Given]:
    # A count after a group or hydrate dot, e.g. (NH4)2 or ·5H2O, carries no unit.
    # Leave every such digit in its original phrase for the substance reader.
    return [given for given in scan_givens(text, CHEMISTRY_UNITS) if given.unit]


def molar_mass_is_given(text: str, formula_end: int) -> bool:
    """A sample in grams or moles leaves its molar mass unknown, unless it is the method
    ("using the molar mass of NaCl").

    An explicit assignment is a given even when its units are missing or wrong.
    Leave validation to the conversion reader instead of answering a different ask.
    """
    if _ASSIGNED_VALUE.match(text, formula_end):
        return True
    # Alone, the g/mol values are the atomic masses to add up ("H = 1.008 g/mol").
    stated = {g.dimension for g in _measurements(_normalize_units(text))}
    samples = {dimension_of(unit) for unit in ("gram", "mole")}
    if not stated & samples:
        return False
    if _BY_MOLAR_MASS.search(text):
        return True
    return dimension_of(_RATE) in stated and not asks_several(text)


def _aliases(name: str) -> tuple[str, ...]:
    """Split a final parenthesized alias without splitting groups in either formula."""
    if name.endswith(")"):
        depth = 0
        for index in range(len(name) - 1, -1, -1):
            if name[index] == ")":
                depth += 1
            elif name[index] == "(":
                depth -= 1
                if not depth:
                    if index and name[index - 1].isspace():
                        return name[:index].strip(), name[index + 1 : -1].strip()
                    break
    return (name,)


def _substance(name: str) -> tuple[str, str | None] | None:
    """A common name and a formula can identify one sample. Check both and any phases."""
    bare, phase = split_phase(name, case_sensitive=True)
    if not bare or split_phase(bare, case_sensitive=True)[1]:
        return None
    formula = None
    for label in _aliases(bare):
        identity, state = split_phase(label, case_sensitive=True)
        found = _formula(identity)
        # NaOAc is the CH3COONa its name writes: one substance, two spellings.
        other = formula and parse_formula(formula) != parse_formula(found or "")
        if not found or other or (phase and state and phase != state):
            return None
        formula, phase = found, phase or state
    return (formula, phase) if formula else None


def _formula(name: str) -> str | None:
    if len(name) > 100:
        return None
    name = _STATE_AFTER.sub("", _QUALIFIER.sub("", name))
    if name.startswith("(") and name.endswith(")") and "(" not in name[1:]:
        name = name[1:-1].strip()
    if name in BY_SYMBOL or (" " not in name and is_formula(name)):
        return name
    if known := NAMED_COMPOUNDS.get(name.lower()):
        return known
    mentions = substance_mentions(name)
    if mentions and len(mentions) == 1 and (mentions[0].start, mentions[0].end) == (0, len(name)):
        return mentions[0].formula
    salt = salt_from_name(name)
    return salt.formula if salt else None


@dataclass(frozen=True)
class Conversion:
    formula: str
    question: Question
    answer_unit: str | None


def _phrases(rest: str) -> Iterator[str]:
    # A symbol immediately after the sample (or "of") keeps its case, even if it
    # spells a linking word. Elsewhere a sentence-initial capital is ordinary prose.
    start = 0
    previous = ""
    for match in _LINK.finditer(rest):
        phrase = rest[start : match.start()].strip()
        if (
            previous in {",", "of"}
            and match[0] in BY_SYMBOL
            and (not phrase or _QUALIFIER.fullmatch(phrase + " "))
        ):
            continue
        yield phrase
        if match["quantity"]:
            yield match["quantity"]
        previous = match[0].lower()
        start = match.end()
    yield rest[start:].strip()


@dataclass(frozen=True)
class _Clause:
    outside: str
    givens: tuple[Given, ...]


def _slots(clauses: list[_Clause], requested: list[str]) -> tuple[str, str, str | None] | None:
    """Every clause contributes a measurement or the one requested result.

    All references to a substance must agree, including those inside labels.
    A substance or condition alone cannot be discarded as another given.
    """
    substances: set[str] = set()
    phases: set[str] = set()
    target = None
    units: set[str] = set()
    for word in requested:
        unit = _UNITS.get(CHEMISTRY_UNITS.expression(word) or "")
        if not unit:
            return None
        units.add(unit)
    for clause in clauses:
        if not clause.givens and (output := _unit_instruction(clause.outside)):
            units.add(output)
            continue
        targets: set[str] = set()
        for word in _phrases(clause.outside):
            if not word:
                continue
            if unit := _UNITS.get(CHEMISTRY_UNITS.expression(word) or ""):
                units.add(unit)
                targets.add("mole" if unit.endswith("mol") else "gram")
            elif quantity := _TARGETS.get(word.lower()):
                targets.add(quantity)
            elif substance := _substance(word):
                formula, phase = substance
                substances.add(formula)
                if phase:
                    phases.add(phase)
            else:
                return None
        if targets:
            if target is not None or len(targets) != 1:
                return None
            target = targets.pop()
        elif not clause.givens:
            return None
    if len(substances) != 1 or len(phases) > 1 or len(units) > 1:
        return None
    output_unit = next(iter(units), None)
    if output_unit:
        dimension = "mole" if output_unit.endswith("mol") else "gram"
        if target and target != dimension:
            return None
        target = dimension
    if not target:
        return None
    suffix = f"({phases.pop()})" if phases else ""
    return substances.pop() + suffix, target, output_unit


def _rate_label(text: str, has_rate: bool) -> str | None:
    """Remove one rate label, keeping the entire substance inside M(...)."""
    label = _LABEL.search(text)
    if not label:
        return text
    if not has_rate or _LABEL.search(text, label.end()):
        return None
    before = text[: label.start()]
    after = text[label.end() :].lstrip()
    if not after.startswith("("):
        return before + " " + after
    depth = 0
    for index, char in enumerate(after):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if not depth:
                name = after[1:index].strip()
                if not _substance(name):
                    return None
                return f"{before},{name},{after[index + 1 :]}"
    return None


def _before_given(before: str, given: Given) -> str | None:
    """Consume a matching input label only within its measurement's clause."""
    label = _GIVEN_LABEL.search(before)
    if not label:
        return before
    symbol = label["symbol"]
    unit = _SYMBOLS[symbol] if symbol else _TARGETS[label["name"].lower()]
    if dimension_of(unit) != given.dimension:
        # "mass of 2 mol" asks for mass, but an assigned symbol must agree.
        return None if symbol else before
    prefix = before[: label.start()]
    if not label["sample"]:
        return prefix
    sample = label["sample"].strip()
    return f"{prefix},{sample}" if _substance(sample) else None


def _clause(
    text: str, start: int, end: int, givens: tuple[Given, ...], measured: list[str]
) -> _Clause | None:
    """Separate the givens from the words around them without moving their offsets."""
    rest = []
    for given in givens:
        before = _before_given(text[start : given.start], given)
        stop = value_end(text.lower(), given)
        if before is None or stop == given.end or stop > end:
            return None
        rest.append(before)
        measured[given.start : stop] = text[given.start : stop]
        start = stop
    rest.append(text[start:end])
    has_rate = any(g.dimension == dimension_of(_RATE) for g in givens)
    outside = _rate_label(",".join(rest), has_rate)
    if outside is None:
        return None
    # A comma marks a removed measurement or label. Only unwrap groups
    # enclosing one of those, leaving all groups on a species for its reader.
    outside = re.sub(r"(?<!\w)\(([^(),]*,[^()]*)\)(?!\w)", r",\1,", outside)
    return _Clause(outside, givens)


def _separate(text: str) -> tuple[list[_Clause], str, list[Given]] | None:
    """Partition by clause first. The sample, optional rate and target can occur in any order."""
    quantities = _measurements(text)
    if not 1 <= len(quantities) <= 2:
        return None
    if len({g.dimension for g in quantities}) != len(quantities):
        return None
    for given in quantities:
        if not _NUMBER.fullmatch(text[given.start : given.end]) or given.value < 0:
            return None
        if given.dimension == dimension_of(_RATE) and given.value == 0:
            return None
    boundaries = [match.span() for match in _CLAUSE_BREAK.finditer(text)]
    # A separate output unit can qualify the single requested result.
    if len(boundaries) > len(quantities) + 1:
        return None
    measured = [" "] * len(text)
    clauses = []
    start = 0
    for end, following in [*boundaries, (len(text), len(text))]:
        givens = tuple(g for g in quantities if start <= g.start < end)
        clause = _clause(text, start, end, givens, measured)
        if clause is None:
            return None
        clauses.append(clause)
        start = following
    return clauses, "".join(measured).rstrip(), quantities


def _confirmed_fact(fact: re.Match[str], formula: str) -> bool:
    """Only an atom count implied by the formula adds no information about the sample."""
    if _formula(fact["substance"]) != split_phase(formula, case_sensitive=True)[0]:
        return False
    element = element_symbol(fact["element"])
    count = fact["count"]
    number = int(count) if count.isdigit() else number_word_value(count)
    return bool(element and number and parse_formula(formula).get(element) == number)


def _another_s_mass(given: Given, formula: str) -> bool:
    """An atom's molar mass beside its gas: "moles of oxygen in 32 g, M = 16 g/mol" counts
    atoms, never the O₂ the name also says."""
    atoms = parse_formula(split_phase(formula, case_sensitive=True)[0])
    if given.dimension != dimension_of(_RATE) or not given.si or list(atoms.values()) != [2]:
        return False
    return abs(given.si * 1000 / molar_mass(next(iter(atoms))) - 1) < 0.1


def _without_request_lead(text: str) -> str:
    """Consume only the question's opening phrases. HI and SO are formulas."""
    start = 0
    while match := _LEAD.match(text, start):
        if is_formula(match[1]) or match[1] in BY_SYMBOL:
            break
        start = match.end()
    return text[start:]


def _without_working_request(text: str) -> str:
    clauses = list(_LAST_CLAUSE.finditer(text))
    if clauses:
        last = clauses[-1]
        clause = text[last.end() :].strip(" .!?").lower()
        if not any(c.isdigit() for c in clause) and EXPLAIN_RE.fullmatch(clause):
            return text[: last.start()].rstrip()
    return text


def _without_closing(text: str) -> str:
    """Take off the thanks and the requests about the answer's form, in any order: none
    of them changes what is asked."""
    while True:
        bare = _SHOWING.sub("", without_answer_only(text))
        sentence = max((m.end() for m in _CLAUSE_BREAK.finditer(bare)), default=0)
        if sentence and _CLOSING.fullmatch(bare[sentence:].strip(" .!,")):
            bare = _JOIN.sub("", bare[:sentence]).rstrip()
        if bare == text:
            return text
        text = bare


def _unit_instruction(clause: str) -> str | None:
    unit = asked_unit(_FORMAT_PREFIX.sub("", clause.strip(" .!?")))
    return _UNITS.get(CHEMISTRY_UNITS.expression(unit) or "") if unit else None


def _without_output_unit(text: str, units: list[str]) -> str:
    """A complete unit request modifies the result, wherever the sample was stated."""
    clauses = list(_LAST_CLAUSE.finditer(text))
    if clauses:
        last = clauses[-1]
        if unit := _unit_instruction(text[last.end() :]):
            units.append(unit)
            return text[: last.start()].rstrip()
    return text


def _without_presentation(text: str, units: list[str]) -> str:
    """Remove presentation clauses from the end in the order the student wrote them.

    The card readers supply the spans. Conditions, extra tasks and measurements
    between instructions stop removal. The original prompt still formats the card.
    """
    text = _without_output_unit(_without_closing(text), units)
    _, _, precision = asked_rounding(text)
    spans = [power_form_span(text), precision]
    for start, end in sorted((span for span in spans if span), reverse=True):
        text = _without_closing(_without_working_request(text))
        if end > len(text) or text[end:].strip(" .!?,;:"):
            break
        text = _JOIN.sub("", _FORMAT_LEAD.sub("", text[:start])).rstrip()
    return _without_output_unit(_without_closing(_without_working_request(text)), units)


def _without_label(text: str) -> str:
    label = _ITEM_LABEL.match(text)
    return text[label.end() :] if label else text


def _calculation(text: str) -> tuple[str, list[str]]:
    """Treat a parenthesized request as a unit. Keep the entire group if it
    includes a sample, a condition or anything other than presentation.
    """
    text = re.sub(r"[^\S\n]+", " ", _without_label(text).strip())
    text = _PRECISION_NOTE.sub("", text)
    text = _BY_MOLAR_MASS.sub(" ", text, count=1).strip(" ,")
    # A named nearest also asks for the result in that unit. Let the target
    # reader check it against any other requested units and dimensions.
    _, _, precision = asked_rounding(text)
    unit = nearest_unit(text[slice(*precision)]) if precision else ""
    units = [unit] if unit else []
    text = _without_presentation(_HOLDER.sub("", _without_request_lead(text)), units)
    group = _PRESENTATION_GROUP.search(text)
    if group and not _without_presentation(group[1].strip(), units).strip(" .!?,;:"):
        text = _without_presentation(text[: group.start()].rstrip(), units)
    return _normalize_units(" ".join(fold_scientific(text).split())), units


def read_conversion(text: str) -> Conversion | None:
    """Do not interpret a sample's unit as an ask, nor g/mol as a sample in grams."""
    if not re.search(r"\d", text) or not re.search(rf"mol|\b(?:{_QUANTITY})\b", text, re.I):
        return None
    text, requested = _calculation(text)
    question_text, _, trailing = text.partition("?")
    # Keep all sample context unless the formula independently confirms it.
    annotation = _ATOM_FACT.fullmatch(trailing.strip())
    if annotation:
        text = question_text
    parts = _separate(text)
    if not parts:
        return None
    clauses, measured, quantities = parts
    slots = _slots(clauses, requested)
    if not slots:
        return None
    formula, target, unit = slots
    if annotation and not _confirmed_fact(annotation, formula):
        return None
    dimension = dimension_of(target)
    if not dimension or any(_another_s_mass(given, formula) for given in quantities):
        return None
    # Keep the scanner's offsets and dimensions. The words describing the target
    # and substance have already been accounted for and must not label a given.
    question = Question(measured, measured.lower(), tuple(quantities), frozenset(), dimension, 0)
    return Conversion(formula, question, unit)
