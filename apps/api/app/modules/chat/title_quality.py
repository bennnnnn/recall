"""Checks for automatic names only, by structure: the script, the length, a bare result.

Whether a message names anything yet ("Help me with my homework", "Ayúdame con mi tarea")
is the title model's call, in any language (``titles._TITLE_RULES``): no word list here
reads the user's wording. A manual rename can be any valid stored title.
"""

import re

from app.core.validation import normalize_locale_code
from app.modules.turn_reading.readable import (
    MATHS_FUNCTION_WORDS,
    in_other_script,
    other_scripts,
)
from app.services.text.text_language import script_of_language

# A bare result ("x = 2", "x = ±2", "42", "-3.5%"): the reply's verdict, unless the user
# wrote just that.
_RESULT = re.compile(r"(?:[a-z]\s*=\s*)?[-+\u2212\u00b1]?\d+(?:[./]\d+)?%?", re.I)
# A history row's name, not a sentence: the rules ask for two to six words.
_MAX_WORDS = 10
_WORDS = re.compile(r"[^\W\d_]{2,}")
_NOTATION = MATHS_FUNCTION_WORDS | {"lim"}


def has_language(words: str) -> bool:
    """Prose in any script: a letter of another script ("हिंदी सीखें", whose vowel signs part
    its letters), or two letters in a row. A bare equation ("2x + 3 = 7") or a photo has none."""
    if in_other_script(words):
        return True
    for word in _WORDS.findall(words.casefold()):
        if word not in _NOTATION and not all(letter in "xyz" for letter in word):
            return True
    return False


def language_conflict(title: str, words: str, locale: str | None = None) -> bool:
    """Use the message when it has language. A bare equation or photo has none.

    A title in another script than the user's words is refused ("Learning Hindi" for "हिंदी
    सीखें"). Words in Latin letters or maths ("sin x = 0.5", "Recommend me a laptop") from a
    user whose app is in another language are named "in the language the user wrote it in
    (their app is in Russian)" (``titles.title_messages``): a title in the app's script
    answers that too."""
    if not has_language(words):
        return False
    if in_other_script(words):
        source, proposed = other_scripts(words), other_scripts(title)
        # Japanese can express the same subject entirely in kana or in kanji.
        japanese = {"HIRAGANA", "KATAKANA", "CJK"}
        if source & japanese and proposed & japanese:
            return False
        return not in_other_script(title) or source.isdisjoint(proposed)
    if in_other_script(title):
        return other_scripts(title) != {script_of_language(normalize_locale_code(locale))}
    # Latin letters on both sides: a loanword or a name ("Crème brûlée", "Día de los
    # Muertos") reads as another language as easily as a translated title does, so the
    # prompt's language line decides, and no title is refused for it.
    return False


def poor_title(title: str, words: str, locale: str | None = None) -> bool:
    if len(title.split()) > _MAX_WORDS:
        return True
    if _RESULT.fullmatch(title) and title.replace(" ", "") != words.replace(" ", ""):
        return True
    return language_conflict(title, words, locale)
