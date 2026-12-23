"""Checks for automatic names only, by structure: the script, the length, a bare result.

Whether a message names anything yet ("Help me with my homework", "Ayúdame con mi tarea")
is the title model's call, in any language (``titles._TITLE_RULES``): no word list here
reads the user's wording. A manual rename can be any valid stored title.
"""

import re
import unicodedata
from itertools import pairwise

from app.core.validation import normalize_locale_code
from app.modules.turn_reading.readable import (
    has_english_word,
    has_other_language_word,
    in_other_script,
    is_name_particle,
    other_language,
    other_scripts,
)
from app.services.stem.function_names import MATH_FUNCTION_NAMES
from app.services.text.text_language import script_of_language

# A bare result ("x = 2", "42", "-3.5%"): the reply's verdict, unless the user wrote just that.
_RESULT = re.compile(r"(?:[a-z]\s*=\s*)?[-+\u2212]?\d+(?:[./]\d+)?%?", re.I)
# A history row's name, not a sentence: the rules ask for two to six words.
_MAX_WORDS = 10
_WORD = re.compile(r"[^\W\d_]+")
_WORDS = re.compile(r"[^\W\d_]{2,}")
_NOTATION = MATH_FUNCTION_NAMES | {"lim", "pi"}


def _folded(word: str) -> str:
    """A word without case or accents: "Crème" and "creme" are one."""
    return "".join(c for c in unicodedata.normalize("NFKD", word.casefold()) if c.isalpha())


def _said(words: str) -> set[str]:
    return {_folded(word) for word in _WORD.findall(words)}


def _beyond_users_words(title: str, said: set[str]) -> str:
    """The title's words the user did not write: a name they wrote ("creme brulee") is
    theirs, whatever accents the title gives it."""
    return " ".join(word for word in _WORD.findall(title) if _folded(word) not in said)


def _preposition(title: str, said: set[str]) -> bool:
    """A particle the user did not write, before a lowercase word they did: the title puts
    their words in another language's frame ("Receta de crème brûlée" for "how to make creme
    brulee"). Before a capital it is a name's ("Le Chatelier", "De Broglie", "La Niña"), and a
    loan phrase of the title's own ("De novo synthesis", "Tour de force", "et al.") frames
    nothing of theirs. Only the name particles ``other_language`` already knows are read
    ("du", "do", "del" are not): a frame it misses is accepted, never a true title refused."""
    return any(
        is_name_particle(word)
        and _folded(word) not in said
        and after[:1].islower()
        and _folded(after) in said
        for word, after in pairwise(_WORD.findall(title))
    )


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

    Words in Latin letters or maths ("sin x = 0.5", "Recommend me a laptop") from a user whose
    app is in another language are named "in the language the user wrote it in (their app is in
    Russian)" (``titles.title_messages``): a title in the app's language answers that too, in
    its script or in Latin letters ("Explicación de la fotosíntesis" in a Spanish app)."""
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
    if normalize_locale_code(locale) != "en":
        return False
    if not has_english_word(words) or has_other_language_word(words):
        return False
    # Stronger evidence than a loanword or a name such as "Las Vegas", and none from the
    # user's own words ("Crème brûlée recipe" for "how to make creme brulee"), which leave
    # the rest to judge: "Receta de" is a preposition and no English.
    said = _said(words)
    rest = _beyond_users_words(title, said)
    if other_language(rest[:1].lower() + rest[1:]):
        return True
    return _preposition(title, said) and not has_english_word(rest)


def _capital_runs(words: str) -> set[str]:
    """Each run of capitals in the user's words: "AI" in "genAI"."""
    runs: set[str] = set()
    run: list[str] = []
    for char in f"{words} ":
        if char.isupper():
            run.append(char)
        elif run:
            runs.add("".join(run))
            run = []
    return runs


def wrote_capitals(title: str, words: str) -> bool:
    """Two capitals the user wrote: a word of theirs, dots aside ("what is A.I.?"), or a run
    of capitals in one ("how does genAI work")."""
    return _folded(title) in _said(words.replace(".", "")) or title in _capital_runs(words)


def poor_title(title: str, words: str, locale: str | None = None) -> bool:
    if len(title.split()) > _MAX_WORDS:
        return True
    # Two capitals name a chat only as the user's own ("AI" for "what is ai"): "OK" or
    # "HI" for a question is a reply's word, not its subject.
    if len(title) == 2 and title.isupper() and not wrote_capitals(title, words):
        return True
    if _RESULT.fullmatch(title) and title.replace(" ", "") != words.replace(" ", ""):
        return True
    return language_conflict(title, words, locale)
