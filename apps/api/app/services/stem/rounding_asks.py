# ruff: noqa: RUF001 -- French writes its elision with a typographic apostrophe.
"""A precision asked in the app's other languages: "da tres cifras significativas", "donne trois
chiffres significatifs", "com três algarismos significativos", "በሦስት ጉልህ አኃዞች", "con dos
decimales", "au dixième près".

Read beside the English (``school_rounding.asked_rounding``) and, as it does, only after a
word that asks it ("con", "da", "à", "donne", "com"; Amharic's "በ", "in", written on the
count): "el número tiene tres cifras significativas" asks none. "Da tres cifras
significativas" was read as no precision at all, and a card of 0.500 mol showed the rule's
0.50 mol (STEM QA, 2026-12-17).
"""

from __future__ import annotations

import re
from typing import Literal

_H = r"[ \t]"

# Counts to six: no class asks more figures or places in words.
_COUNTS = {
    # Spanish, French, Portuguese
    "un": 1,
    "una": 1,
    "uno": 1,
    "une": 1,
    "um": 1,
    "uma": 1,
    "dos": 2,
    "deux": 2,
    "dois": 2,
    "duas": 2,
    "tres": 3,
    "trois": 3,
    "três": 3,
    "cuatro": 4,
    "quatre": 4,
    "quatro": 4,
    "cinco": 5,
    "cinq": 5,
    "seis": 6,
    "six": 6,
    # Amharic ("በሦስት", "in three", writes its preposition on the word)
    "አንድ": 1,
    "ሁለት": 2,
    "ሦስት": 3,
    "ሶስት": 3,
    "አራት": 4,
    "አምስት": 5,
    "ስድስት": 6,
}
_COUNT = "|".join(sorted(_COUNTS, key=len, reverse=True))
# Each noun in the singular too: a count of one ("una cifra significativa", "une décimale",
# "uma casa decimal", "1 decimal") asks as any other (review of #3109, round 2).
_FIGURES = (
    rf"cifras?{_H}+significativas?|chiffres?{_H}+significatifs?"
    rf"|algarismos?{_H}+significativos?|ጉልህ{_H}+አ[ሃኃ](?:ዞች|ዝ)"
)
_PLACES = (
    rf"(?:cifras?{_H}+|lugares?{_H}+)?decimal(?:es)?|décimales?"
    rf"|chiffres?{_H}+après{_H}+la{_H}+virgule|casas?{_H}+decima(?:is|l)"
)

# "al entero más cercano", "au degré près", "ao décimo mais próximo": the places of each.
_NEAREST_WORDS = {
    0: r"entero|grado|kelvin|unidad|l['’]unité|l['’]entier|degré|inteiro|grau|unidade",
    1: r"décima|dixième|décimo",
    2: r"centésima|centième|centésimo",
    3: r"milésima|millième|milésimo",
}
_NEAREST = "|".join(rf"(?P<n{places}>{words})" for places, words in sorted(_NEAREST_WORDS.items()))
# The words a precision is asked after: "con", "a", "en", "da", "usa", "redondea a", "avec", "à",
# "donne", "utilise", "arrondis à", "com", "em", "dê", "use", "arredonde para".
_LEAD = (
    rf"con|a|en|da|dé|dame|usa|usando|redondea(?:do|r)?{_H}+a|avec|à|donne[rz]?|utilise[rz]?"
    rf"|arrondi[rst]?{_H}+à|com|em|dê|use|arredond[ae]r?{_H}+(?:a|para)"
)
OTHER_ROUNDING = re.compile(
    rf"(?:(?<!\w)(?:{_LEAD}){_H}+|(?<!\w)በ)(?P<count>\d{{1,2}}|{_COUNT}){_H}+(?:(?P<figures>{_FIGURES})|(?P<places>{_PLACES}))"
    rf"(?!\w)"
    # "al grado más cercano", "à l'unité près", "au dixième près", "à unidade mais próxima"
    rf"|(?<!\w)(?:al?|à|au|ao|a{_H}+la){_H}*(?:{_NEAREST})"
    rf"(?:{_H}+(?:más{_H}+(?:cercan[oa]|próxim[oa])|mais{_H}+próxim[oa])|{_H}+près)(?!\w)",
    re.IGNORECASE,
)


# "Con un decimal", "redondea a un decimal": a bare "decimal" after a count in words is a
# place only after these.
_WITH = re.compile(r"(?:con|redonde\w*)\b", re.IGNORECASE)


# A precision with where it is said: (significant figures, decimal places, (start, end)).
Asked = tuple[int, int, tuple[int, int]]


def other_roundings(text: str) -> list[Asked]:
    """Every precision ``text`` asks in another language, as ``school_rounding`` reads
    English."""
    found: list[Asked] = []
    for match in OTHER_ROUNDING.finditer(text):
        span = match.span()
        nearest = next((p for p in _NEAREST_WORDS if match.group(f"n{p}")), None)
        if nearest is not None:
            found.append((0, nearest, span))
            continue
        said = match.group("count").lower()
        places = match.group("places") or ""
        if places.lower() == "decimal" and not said.isdigit() and not _WITH.match(match.group(0)):
            continue  # "convierte 3/4 a un decimal" asks a decimal number, not a place
        count = int(said) if said.isdigit() else _COUNTS[said]
        found.append((count, -1, span) if match.group("figures") else (0, count, span))
    return found


# Which of several precisions is the answer's. "Keep 4 significant figures during the
# calculation and give the final answer to 2 significant figures", "Use g = 9.81 m/s² (3
# s.f.) … giving your answer to 1 decimal place", "A ruler measures with 2 decimal places":
# a precision said of the working, a constant or an instrument is not the answer's (review
# of #3109). Each is read in its clause (between stops, commas and "and").
_CLAUSE_END = re.compile(r"[;?!\n,]|\.(?=\s|$)|\b(?:and|y|et|e)\b", re.IGNORECASE)
_WORKING = re.compile(
    r"\b(?:during|intermediate|interim|steps?|working|throughout|calculations?|carry|carrying"
    r"|durante|intermedi\w*|pasos|cálculos?|pendant|étapes?|calculs?|etapas?)\b",
    re.IGNORECASE,
)
_ANSWER = re.compile(
    r"\b(?:answers?|final|result|give|giving|report|express|round(?:ed)?|state|find"
    r"|respuesta|resultado|réponse|résultat|resposta|da|dé|dê|donne[rz]?)\b|መልስ",
    re.IGNORECASE,
)
# What an instrument reads to, just before the precision: "measures with", "reads to".
_INSTRUMENT = re.compile(
    r"\b(?:measures?|reads?|accurate|precise|graduated|marked)\s*$", re.IGNORECASE
)


def _clause(text: str, start: int, end: int) -> tuple[str, str]:
    """The clause a precision is said in, before it and whole."""
    ends = [found.end() for found in _CLAUSE_END.finditer(text, 0, start)]
    after = _CLAUSE_END.search(text, end)
    before = text[ends[-1] if ends else 0 : start]
    return before, before + text[start : after.start() if after else len(text)]


def _said_of(text: str, asked: Asked) -> Literal["answer", "working", "plain", "other"]:
    """What the precision is of: the answer, its working ("keep 4 s.f. during the
    calculation"), nothing named, or another thing: a constant ("g = 9.81 (3 s.f.)") or an
    instrument, never the answer's."""
    start, end = asked[2]
    before, whole = _clause(text, start, end)
    if _INSTRUMENT.search(text[:start]) or (text[start] in ",(" and "=" in before):
        return "other"
    if _WORKING.search(whole):
        return "working"
    return "answer" if _ANSWER.search(whole) else "plain"


def may_be_the_answers(text: str, asked: Asked) -> bool:
    """Neither the working's, a constant's nor an instrument's."""
    return _said_of(text, asked) in ("answer", "plain")


def answer_precision(text: str, found: list[Asked]) -> Asked | None:
    """Of the precisions ``text`` states (``found``), the answer's: the first said of the
    answer ("give the final answer to", "your answer"), else the first said of nothing
    else, else the first said of the working (only another precision outranks it); never
    one said of a constant ("g = 9.81 (3 s.f.)") or an instrument."""
    said = [(_said_of(text, ask), ask) for ask in sorted(found, key=lambda ask: ask[2][0])]
    # The working's words only choose between precisions: one said alone is the answer's
    # ("Do the calculation to 3 s.f.").
    for wanted in ("answer", "plain", "working"):
        for kind, ask in said:
            if kind == wanted:
                return ask
    return None
