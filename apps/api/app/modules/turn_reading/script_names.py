"""Whether a line names a language whose script a reply may then write.

"How do you say hello in Mandarin?", "¿Cómo se escribe mi nombre en japonés?", "Çince
merhaba nedir?": the reply is right to hold Chinese characters, though nothing in the
chat holds one yet. A reply's stray letters of a script the chat never uses are cut
(``chat.stray_script``) unless the line names that script's language, its country or its
writing, in one of the app's languages (en, es, fr, pt, ru, tr, hi, am).

A word is read from its start ("Taiwanese", "japonés"); a stem that is also an everyday
word ("chinos", "mandarinas", Hindi "चीनी", sugar) is held to the forms that name the
language, and a look-alike stays out ("chin", "characters in a story").
"""

from __future__ import annotations

import re
from typing import Literal

from app.core.validation import unify_devanagari

StrayScriptName = Literal["han", "myanmar"]

# The stem lists are named in lower case: ``prompt_rule_text`` reads turn_reading's upper-case
# constants as the prompt's rules, and a word list is none ("lunar new year" in a reply is no
# leaked rule).
# Chinese characters: Chinese itself and its varieties, the places that write them, the
# festivals and arts written in them, Japanese (kanji) and old Korean (hanja).
_han_stems = (
    # en, es, fr, pt: never "chinos" (trousers), "chinelos" (sandals), "fine china", or
    # "mandarinas" (tangerines).
    r"chinese", r"chinês", r"chinesa", r"chinois", r"chino(?!\w)", r"chine(?!\w)",
    r"(?<!fine )(?<!bone )china(?!\w)", r"mandar(?:in|ín|im)(?!\w)",
    r"canton(?:ese|és|ais|ês)", r"taiw[aá]n", r"taïwan", r"hokkien", r"hakka(?!\w)",
    r"teochew", r"min ?nan(?!\w)", r"hong ?kong", r"jap(?:an|ón|on|ão)", r"kanji", r"hanzi",
    r"hanja", r"pinyin", r"lunar new year", r"spring festival", r"año nuevo (?:lunar|chino)",
    r"nouvel an (?:lunaire|chinois)", r"ano novo (?:lunar|chinês)", r"calligraph",
    r"caligraf",
    # "characters" as writing, never a story's: "the character for 'water'", "in characters".
    r"characters? for (?:the word|the name|my name|[\"'“\u2018])", r"in characters(?!\w)",
    r"stroke order", r"en caracteres(?!\w)", r"en caractères", r"em caracteres(?!\w)",
    r"orden de (?:los )?trazos", r"ordre des traits", r"ordem dos traços",
    # tr: "Çince", "Çincede", "Çinliler", "Çin", "Çin'de"; never "çini" (tile) or "çinko"
    # (zinc): only the bare "çin" must end there.
    r"çince", r"çinli", r"çin(?!\w)", r"kanton", r"tayvan", r"kaligraf", "ay yeni y\u0131l\u0131",
    # ru: never "мандарин" (a tangerine) alone
    r"кита[йяюе]", r"мандаринск", r"путунхуа", r"кантон", r"тайван", r"гонконг", r"хакка",
    r"япон", r"иероглиф", r"кандзи", r"пиньин", r"каллиграф", r"лунный новый год",
    # hi: "चीन" (China), "चीनी भाषा" and saying a thing in it; never "चीनी" alone (sugar too)
    r"चीन(?![\u093e-\u094d])", r"चीनी भाषा",
    # "चीनी में पता कैसे कहते हैं?" (how do you say it in Chinese): said or written in it.
    r"चीनी में[^?।\n]{0,40}(?:कह|लिख|बोल)", r"मंदारिन", r"जापान", r"कांजी", r"ताइवान",
    r"हांग ?कांग", r"सुलेख", r"चंद्र नव वर्ष",
    # am, after a prefix or not ("በቻይንኛ", in Chinese)
    r"(?:[በለየከ]|ወደ)?(?:ቻይና|ቻይን|ጃፓን|ታይዋን|ሆንግ ?ኮንግ)",
)  # fmt: skip

# Burmese: the model wrote its letters inside Amharic replies (2026-12-13).
_myanmar_stems = (
    r"burm", r"birman", r"birmân", r"myanmar", r"бирм", r"мьянм",
    r"बर्म", r"म्यांमार", r"(?:[በለየከ]|ወደ)?(?:በርማ|ምያንማር)",
)  # fmt: skip


def _names(stems: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w)(?:{'|'.join(stems)})", re.IGNORECASE)


_NAMES: dict[StrayScriptName, re.Pattern[str]] = {
    "han": _names(_han_stems),
    "myanmar": _names(_myanmar_stems),
}


def names_script_language(line: str, script: StrayScriptName) -> bool:
    """The line names a language, country or writing that ``script`` writes."""
    # "ÇİNCE" casefolds its İ to i and a dot above it: the dot goes, so it reads "çince".
    folded = unify_devanagari(line).casefold().replace("i\u0307", "i")
    return bool(line) and _NAMES[script].search(folded) is not None
