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

# A title that is only the reply's result: a number, or values for letters, alone or in a
# list, the last with its unit ("42", "x = 2", "x = ±2", "x = 2,5", "x = 1e3", "x = 2, 3",
# "x = -2 or x = 2", "v = 10 m/s"). A title that says more ("Ball of mass m = 2 kg thrown
# upward") is a name.
# Consume a decimal comma only once so a compact numeric list doesn't branch
# into every possible combination of decimals and separators.
_VALUE = r"(?:[^\W\d_]\s*=\s*)?[-+\u2212\u00b1]?\d+(?:[.,/]\d+)?+(?:[eE][-+\u2212]?\d+)?%?"
_SYMBOL = r"[^\W\d_]{1,3}(?:[²³]|\^[23])?"
_UNIT = rf"(?:\s*{_SYMBOL}(?:/{_SYMBOL})?)?"
_RESULT = re.compile(rf"{_VALUE}(?:(?:\s*[,;]\s*|\s+[^\W\d_]{{1,3}}\s+){_VALUE})*{_UNIT}")
# A history row's name, not a sentence: the rules ask for two to six words. Only words count,
# never maths' spaced signs ("Solving 2x + 3y = 7 and x - y = 1" has two).
_MAX_WORDS = 10
_WORDS = re.compile(r"[^\W\d_]{2,}")
# A title all in brackets is the model's note, not a name: "[No response generated]" on a
# chat that opened with "Tell me one joke".
_NOTE = re.compile(r"[\[(<{【\uff08][^\[\](){}<>]+[\])>}】\uff09]")


def is_prose(token: str) -> bool:
    """``token`` is a word, not a number, a sign or a piece of a sum ("x^3")."""
    return _WORDS.search(token) is not None or not re.search(r"[\d+*/^=×÷·√−-]", token)  # noqa: RUF001 - maths signs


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


def _supplied_value(title: str, words: str) -> bool:
    """Allow a complete subject in 'Graph x = 2', without matching '2x = 2' or 'x = 2.5'."""

    operators = r"=+\-\u2212*/^\u00d7÷"

    def normalize(text: str) -> str:
        text = " ".join(text.split())
        return re.sub(rf" *([,;{operators}]) *", r"\1", text)

    # Permit both "42kg" and "42 kg". Only loosen the boundary where the
    # proposed title has a unit, so a numeric prefix still cannot match "2y".
    parts = re.split(r"(?<=\d) *(?=[^\W\d_])", normalize(title))
    value = " *".join(map(re.escape, parts))
    # A following factor can be implicit: 2(y + 1), 2 y or 2 sin (y).
    continued = rf"[\w{operators}]|[.,]\d| *[([]| +[^\W\d_]+ *\(| +[^\W\d_]\b"
    return bool(re.search(rf"(?<![\w.{operators}]){value}(?!{continued})", normalize(words)))


def poor_title(
    title: str, words: str, locale: str | None = None, *, language_words: str | None = None
) -> bool:
    """``words`` are the message's; ``language_words`` the user's own before an attachment,
    which the language check reads (a file's text may be in any language)."""
    if (
        sum(bool(_WORDS.search(part)) or in_other_script(part) for part in title.split())
        > _MAX_WORDS
    ):
        return True
    if _RESULT.fullmatch(title) and not _supplied_value(title, words):
        return True
    if _NOTE.fullmatch(title) and title.casefold() not in words.casefold():
        return True
    return language_conflict(title, words if language_words is None else language_words, locale)
