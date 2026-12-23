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

# A bare number ("42", "-3.5%"), and a lone letter given a value ("x = 2", "x = ±2", the "x =
# 2" of "x = 2, 3"): the reply's verdict, unless the user wrote it. "2x = 8" holds none.
_NUMBER = r"[-+\u2212\u00b1]?\d+(?:[./]\d+)?%?"
_BARE_NUMBER = re.compile(_NUMBER)
_ASSIGNED = re.compile(rf"(?<![\w)\]])[^\W\d_]\s*=\s*{_NUMBER}(?!\w|[.,/]\d)")
# What follows a value: a word, or one character.
_AFTER = re.compile(r"\s*([^\W\d_]+|\S)?")
# An expression that goes on past its number ("y = 2 sin(x)", "y = 2 x + 1").
_GOES_ON = "+-\u2212*/^(\u00d7\u00b7"
# A history row's name, not a sentence: the rules ask for two to six words.
_MAX_WORDS = 10
_WORDS = re.compile(r"[^\W\d_]{2,}")
_NOTATION = MATHS_FUNCTION_WORDS | {"lim"}


def _latin_prose(words: str) -> bool:
    """A word of two or more letters outside another script and maths notation ("sin", "xy")."""
    return any(
        word not in _NOTATION
        and not all(letter in "xyz" for letter in word)
        and not in_other_script(word)
        for word in _WORDS.findall(words.casefold())
    )


def _mostly_latin(words: str) -> bool:
    """More words of Latin prose than words of another script."""
    latin = other = 0
    for word in words.split():
        if in_other_script(word):
            other += 1
        elif _latin_prose(word):
            latin += 1
    return latin > other


def has_language(words: str) -> bool:
    """Prose in any script: a letter of another script ("हिंदी सीखें", whose vowel signs part
    its letters), or two letters in a row. A bare equation ("2x + 3 = 7") or a photo has none."""
    return in_other_script(words) or _latin_prose(words)


def _values(text: str) -> set[str]:
    """Each letter given a whole value ("x = 2" in "x = 2, 3" or "Given x = 2."), spaces aside:
    never the "y = 2" of "y = 2 sin(x)", whose side goes on past its number."""
    found = set()
    for match in _ASSIGNED.finditer(text):
        after = _AFTER.match(text, match.end())
        nxt = after.group(1) if after else None
        if nxt and (
            nxt[0] in _GOES_ON
            or nxt[0].isdigit()
            or (nxt.isalpha() and (len(nxt) == 1 or nxt.casefold() in _NOTATION))
        ):
            continue
        found.add(match.group().replace(" ", ""))
    return found


def _states_a_result(title: str, words: str) -> bool:
    """A bare number, or a letter given a value the user's words do not give it."""
    if _BARE_NUMBER.fullmatch(title):
        return title.replace(" ", "") != words.replace(" ", "")
    return not _values(title) <= _values(words)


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
        if not in_other_script(title):
            # A request mostly in Latin prose around the other script ("Translate नमस्ते into
            # English") is in its own language; one naming a Latin thing ("Научи меня
            # Python") is not.
            return not _mostly_latin(words)
        return source.isdisjoint(proposed)
    if in_other_script(title):
        return other_scripts(title) != {script_of_language(normalize_locale_code(locale))}
    # Latin letters on both sides: a loanword or a name ("Crème brûlée", "Día de los
    # Muertos") reads as another language as easily as a translated title does, so the
    # prompt's language line decides, and no title is refused for it.
    return False


def poor_title(title: str, words: str, locale: str | None = None) -> bool:
    if len(title.split()) > _MAX_WORDS:
        return True
    if _states_a_result(title, words):
        return True
    return language_conflict(title, words, locale)
