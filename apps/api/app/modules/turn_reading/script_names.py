"""Whether a line names a language whose script a reply may then write.

"How do you say hello in Mandarin?", "¿Cómo se escribe mi nombre en japonés?", "Çince
merhaba nedir?": the reply is right to hold Chinese characters, though nothing in the
chat holds one yet. A reply's stray letters of a script the chat never uses are cut
(``chat.stray_script``) unless the line names that script's language, its country or its
writing, in one of the app's languages (en, es, fr, pt, ru, tr, hi, am).

A word is read from its start: "chinese", "Chinesisch" and "Chinatown" all name China. The
stems are long enough to name nothing else ("chin" alone is a face's).
"""

from __future__ import annotations

import re
from typing import Literal

from app.core.validation import unify_devanagari

StrayScriptName = Literal["han", "myanmar"]

# Chinese characters: Chinese itself, Japanese (kanji) and old Korean (hanja) write them.
_HAN_STEMS = (
    # en, es, fr, pt
    r"chin(?:a|e|o|ê)", r"mandar(?:in|ín|im)", r"canton(?:ese|és|ais|ês)",
    r"jap(?:an|ón|on|ão)", r"kanji", r"hanzi", r"hanja", r"pinyin",
    # tr: "Çince", "Çincede", "Çinliler", "Çin", "Çin'de"; never "çini" (tile) or "çinko"
    # (zinc): only the bare "çin" must end there.
    r"çince", r"çinli", r"çin(?!\w)", r"kanton",
    # ru
    r"кита[йяюе]", r"мандарин", r"кантон", r"япон", r"иероглиф", r"кандзи", r"пиньин",
    # hi
    r"चीन", r"मंदारिन", r"जापान", r"कांजी",
    # am, after a prefix or not ("በቻይንኛ", in Chinese)
    r"(?:[በለየከ]|ወደ)?(?:ቻይና|ቻይን|ጃፓን)",
)  # fmt: skip

# Burmese: the model wrote its letters inside Amharic replies (2026-12-13).
_MYANMAR_STEMS = (
    r"burm", r"birman", r"birmân", r"myanmar", r"бирм", r"мьянм",
    r"बर्म", r"म्यांमार", r"(?:[በለየከ]|ወደ)?(?:በርማ|ምያንማር)",
)  # fmt: skip


def _names(stems: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w)(?:{'|'.join(stems)})", re.IGNORECASE)


_NAMES: dict[StrayScriptName, re.Pattern[str]] = {
    "han": _names(_HAN_STEMS),
    "myanmar": _names(_MYANMAR_STEMS),
}


def names_script_language(line: str, script: StrayScriptName) -> bool:
    """The line names a language, country or writing that ``script`` writes."""
    # "ÇİNCE" casefolds its İ to i and a dot above it: the dot goes, so it reads "çince".
    folded = unify_devanagari(line).casefold().replace("i\u0307", "i")
    return bool(line) and _NAMES[script].search(folded) is not None
