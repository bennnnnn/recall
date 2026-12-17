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
_FIGURES = (
    rf"cifras{_H}+significativas|chiffres{_H}+significatifs|algarismos{_H}+significativos"
    rf"|ጉልህ{_H}+አ[ሃኃ]ዞች"
)
_PLACES = (
    rf"(?:cifras{_H}+|lugares{_H}+)?decimales|décimales|chiffres{_H}+après{_H}+la{_H}+virgule"
    rf"|casas{_H}+decimais"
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


def other_rounding(text: str) -> tuple[int, int, tuple[int, int]] | None:
    """(significant figures, decimal places, the span that asks) for the first precision
    ``text`` asks in another language, as ``school_rounding.asked_rounding`` reads English;
    None for none."""
    found = OTHER_ROUNDING.search(text)
    if found is None:
        return None
    span = found.span()
    for places in _NEAREST_WORDS:
        if found.group(f"n{places}"):
            return 0, places, span
    said = found.group("count").lower()
    count = int(said) if said.isdigit() else _COUNTS[said]
    return (count, -1, span) if found.group("figures") else (0, count, span)
