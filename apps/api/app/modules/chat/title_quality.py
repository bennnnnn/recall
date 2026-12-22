"""Checks for automatic names only, by structure: the script, the length, a bare result.

Whether a message names anything yet ("Help me with my homework", "Ayúdame con mi tarea")
is the title model's call, in any language (``titles._TITLE_RULES``): no word list here
reads the user's wording. A manual rename can be any valid stored title.
"""

import re
import unicodedata

from app.core.validation import normalize_locale_code
from app.modules.turn_reading.readable import (
    has_english_word,
    has_other_language_word,
    in_other_script,
    other_language,
    other_scripts,
)
from app.services.text.text_language import script_of_language

# A bare result ("x = 2", "42", "-3.5%"): the reply's verdict, unless the user wrote just that.
_RESULT = re.compile(r"(?:[a-z]\s*=\s*)?[-+\u2212]?\d+(?:[./]\d+)?%?", re.I)
# A history row's name, not a sentence: the rules ask for two to six words.
_MAX_WORDS = 10
_TWO_LETTERS = re.compile(r"[^\W\d_]{2}")
_WORD = re.compile(r"[^\W\d_]+")


def _folded(word: str) -> str:
    """A word without case or accents: "Crème" and "creme" are one."""
    return "".join(c for c in unicodedata.normalize("NFKD", word.casefold()) if c.isalpha())


def _beyond_users_words(title: str, words: str) -> str:
    """The title's words the user did not write: a name they wrote ("creme brulee") is
    theirs, whatever accents the title gives it."""
    said = {_folded(word) for word in _WORD.findall(words)}
    return " ".join(word for word in _WORD.findall(title) if _folded(word) not in said)


def has_language(words: str) -> bool:
    """Prose in any script: a letter of another script ("हिंदी सीखें", whose vowel signs part
    its letters), or two letters in a row. A bare equation ("2x + 3 = 7") or a photo has none."""
    return in_other_script(words) or bool(_TWO_LETTERS.search(words))


def language_conflict(title: str, words: str, locale: str | None = None) -> bool:
    """Use the message when it has language. A bare equation or photo has none.

    Words in Latin letters or maths ("sin x = 0.5", "Recommend me a laptop") from a user whose
    app is in another language are named "in the language the user wrote it in (their app is in
    Russian)" (``titles.title_messages``): a title in the app's language answers that too, in
    its script or in Latin letters ("Explicación de la fotosíntesis" in a Spanish app)."""
    if not has_language(words):
        return False
    if in_other_script(words):
        return not in_other_script(title) or other_scripts(words).isdisjoint(other_scripts(title))
    if in_other_script(title):
        return other_scripts(title) != {script_of_language(normalize_locale_code(locale))}
    if normalize_locale_code(locale) != "en":
        return False
    # Stronger evidence than a loanword or a name such as "Las Vegas", and none from the
    # user's own words ("Crème brûlée recipe" for "how to make creme brulee").
    rest = _beyond_users_words(title, words)
    return (
        has_english_word(words)
        and not has_other_language_word(words)
        and other_language(rest[:1].lower() + rest[1:])
    )


def poor_title(title: str, words: str, locale: str | None = None) -> bool:
    if len(title.split()) > _MAX_WORDS:
        return True
    if _RESULT.fullmatch(title) and title.replace(" ", "") != words.replace(" ", ""):
        return True
    return language_conflict(title, words, locale)
