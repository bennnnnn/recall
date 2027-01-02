# ruff: noqa: RUF001, RUF003 - the Turkish dotless i is part of language names matched below
"""The app's language, held when the user writes in it, whatever a memory says.

An English app answered "Teach me how to improve recall" in Spanish (2026-10-24): a saved
memory said "User prefers replies in Spanish". The app's language line, ranking a saved
memory last, did not hold: three replies of three stayed Spanish while the memory was in
the prompt. Reading memory facts for settings hid real ones ("User answers customer emails
in Spanish at work"), so the message is read instead, and a note beside it says to reply in
the app's language when the message is plainly written in it.

The note only ever names the app's language, so a misread message gets no note rather than
a wrong one. It is left out when the reading is unsure (one stray word: "Los Angeles
weather"; a Cyrillic name in an English line), and whenever a language is named — in the
message ("write an email in Spanish", "translate …"), earlier in the chat ("reply in
Spanish from now on", "Teach me Spanish") or in their custom instructions, in any of the
app's languages ("responde en inglés", "अंग्रेज़ी में जवाब दो"): that choice is theirs. Only
when the newest line naming one names the message's own language ("Back to English", then an
English line) is the message's language the reply's. A
line of two words or fewer after a user line in another language ("yes" after a Spanish
problem, sofia#150) gets none either: a word any chat uses keeps the conversation's language.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.core.validation import LOCALE_NAMES, normalize_locale_code, unify_devanagari
from app.modules.chat.prompt_constants.reply_missed import says_it_missed_in_english
from app.modules.todos import language_evidence
from app.modules.turn_reading.readable import unreadable
from app.services.text.md_fence_scan import without_fences
from app.services.text.text_normalize import straighten_apostrophes

_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")
# English words the app's other languages do not write ("has" is Spanish, "for" and "do"
# Portuguese, "me", "no", "a", "in" several). "What if I apply the same force for only half
# the time?" read as no plain language with too few of them (student chat QA, 2026-12-17).
_ENGLISH = frozenset(
    {
        "the", "is", "are", "were", "to", "of", "and", "with", "what", "how", "why", "when",
        "where", "who", "which", "my", "you", "your", "it", "this", "that", "does", "please",
        "teach", "tell", "explain", "help", "show", "give", "about", "from", "have", "not",
        "yes", "make", "want", "need", "know", "think", "should", "would", "could", "just",
        "get", "thanks", "thank", "hello", "hey", "don't", "i'm", "it's", "what's", "can't",
        "mean", "understand", "if", "only", "same", "did", "their", "both", "will", "they",
        "we", "our", "there", "then", "than", "into", "been", "doesn't", "didn't", "isn't",
        "i've", "i'll", "you're", "let's",
    }
)  # fmt: skip
_SCRIPTS = ("ru", "am", "hi")
_LATIN_WORDS = 2
# English words are at least this share of a message's words before it is English: "the" in
# "Quiero aprender sobre The Beatles" is a title, not the language.
_ENGLISH_SHARE = 0.3
# A short message of English words alone ("What?", "Thanks") is English too.
_SHORT_WORDS = 3
# Letters and marks English does not write: a Spanish line quoting "please send the report"
# or a Polish "Jak to działa?" is not English.
# Case is spelled out: under re.IGNORECASE the dotless "ı" matched every English "i".
_MARKS = "ñçäöüãõàâêîôûèìòùáéíóúşğœæøåłśźżćńęąčřžšěůő"
_NOT_ENGLISH_MARK = re.compile(f"[¿¡ßıİ{_MARKS}{_MARKS.upper()}]")
_INLINE_CODE = re.compile(r"`[^`\n]*`")
# Language names in Hindi, before "में" (in): "अंग्रेज़ी में", "जर्मन में" (not "जर्मनी में",
# in Germany). Written with the dotted letter as a letter and its dot (``unify_devanagari``).
_HI_NAMES = (
    "हिन्दी|हिंदी|अंग्रेज़ी|अंग्रेजी|स्पेनिश|स्पैनिश|फ्रेंच|फ़्रेंच|फ्रांसीसी|पुर्तगाली|रूसी|तुर्की भाषा|"
    "अम्हारिक|जर्मन|इतालवी|इटालियन|जापानी|अरबी|उर्दू|बंगाली|तमिल|तेलुगु|मराठी|गुजराती|पंजाबी"
)
_NAMES = (
    r"(?:english|ingl[eé]s|anglais|englisch|inglese|ingil[iı]zce|spanish|espa[nñ]ol|"
    r"espagnol|spanisch|spagnolo|espanhol|[iı]spanyolca|french|fran[cç]ais|franc[eé]s|"
    r"franz[oö]sisch|francese|franc[eê]s|frans[iı]zca|german|deutsch|alem[aá]n|alem[aã]o|"
    r"allemand|tedesco|almanca|italian|italiano|italien|italienisch|[iı]talyanca|portuguese|"
    r"portugu[eêé]s|portugais|portugiesisch|portoghese|portekizce|russian|ruso|russe|russisch|"
    r"russo|rus[cç]a|turkish|t[uü]rk[cç]e|turco|turc|t[uü]rkisch|amharic|am[aá]rico|"
    r"amharique|amharisch|amarico|английск\w*|русск\w*|испанск\w*|французск\w*|немецк\w*|"
    r"итальянск\w*|португальск\w*|турецк\w*|амхарск\w*|хинди|እንግሊዝኛ|አማርኛ|hindi|"
    rf"{_HI_NAMES})"
)
# A language named as a language, in any app language: "in Spanish", "en inglés", "auf
# Englisch", "на английском", "по-английски", "teach me Spanish", "Spanish lessons". Not
# "Italian restaurants", "French toast" or "German shepherd".
# Of these, the forms that choose the reply's language: "in Spanish", "back to English",
# "reply in French", "English please", "Spanish from now on". A language named as a subject
# ("English class", "learn Spanish", "English words") chooses none: after "Reply in Spanish
# from now on", "I have English class tomorrow" is still answered in Spanish (review of #3106).
_CHOICE_FORMS = (
    rf"\b(?:in|into|to|en|auf|em|al|à|ins|в|на|da)\s+(?:the\s+)?{_NAMES}(?![\w-])"
    rf"|по-(?:английски|русски|испански|французски|немецки|итальянски|португальски|турецки)"
    rf"|(?<![\u0900-\u097f])(?:{_HI_NAMES})\s+(?:में|भाषा)"
    rf"|\b(?:reply|answer|respond|write|talk|speak)\s+{_NAMES}(?![\w-])"
    rf"|{_NAMES}\s+(?:please|only|from now on)\b"
    # Amharic writes "in" on the name: "በአማርኛ" (in Amharic).
    r"|በ(?:አማርኛ|እንግሊዝኛ)"
)
_REPLY_CHOICE = re.compile(_CHOICE_FORMS, re.IGNORECASE)
_LANGUAGE_NAME = re.compile(
    rf"{_CHOICE_FORMS}"
    rf"|\b(?:speak\w*|learn\w*|teach(?:\s+me)?|stud\w*|practi[cs]\w*)\s+{_NAMES}(?![\w-])"
    rf"|{_NAMES}\s+(?:lessons?|class(?:es)?|words?|grammar|vocabulary)\b",
    re.IGNORECASE,
)
# Which app language a named language is: "Back to English" under an English line names the
# language the line is written in, and holds it.
_NAMED = {
    code: re.compile(names, re.IGNORECASE)
    for code, names in {
        "en": r"english|ingl[eé]s|anglais|englisch|inglese|ingil[iı]zce|английск|እንግሊዝኛ|अंग्रेज़ी|अंग्रेजी",
        "es": r"spanish|espa[nñ]ol|espagnol|spanisch|spagnolo|espanhol|[iı]spanyolca|испанск|स्पेनिश|स्पैनिश",
        "fr": r"french|fran[cç]ais|franc[eéê]s|franz[oö]sisch|francese|frans[iı]zca|французск|फ्रेंच|फ़्रेंच|फ्रांसीसी",
        "pt": r"portuguese|portugu[eêé]s|portugais|portugiesisch|portoghese|portekizce|португальск|पुर्तगाली",
        "ru": r"russian|ruso|russe|russisch|russo|rus[cç]a|русск|रूसी",
        "tr": r"turkish|t[uü]rk[cç]e|turco|turc|t[uü]rkisch|турецк|तुर्की",
        "am": r"amharic|am[aá]rico|amharique|amharisch|amarico|амхарск|አማርኛ|अम्हारिक",
        "hi": r"hindi|хинди|हिन्दी|हिंदी",
    }.items()
}
# "Use my language", "responde en mi idioma": custom instructions about the reply language.
_LANGUAGE_WORD = re.compile(
    r"\b(?:language|idioma|langue|sprache|lingua|língua|dil)\b|язык|भाषा", re.I
)
_TRANSLATE = re.compile(r"\b(?:translat|tradu|[uü]bersetz|[cç]evir)\w*|перев[её]\w*|अनुवाद", re.I)


def _english(text: str, words: list[str], evidence: dict[str, int]) -> bool:
    """English words make up a real share of the message, and nothing says otherwise."""
    if evidence or _NOT_ENGLISH_MARK.search(text):
        return False
    english = sum(word in _ENGLISH for word in words)
    if english == len(words) and 0 < english <= _SHORT_WORDS:
        return True
    return english >= _LATIN_WORDS and english >= _ENGLISH_SHARE * len(words)


def _plainly(text: str) -> str | None:
    """'en', another app language's code, or None when the message is not plainly one."""
    text = _INLINE_CODE.sub(" ", without_fences(text, " "))
    evidence = language_evidence(text)
    letters = sum(char.isalpha() for char in text)
    for code in _SCRIPTS:
        if evidence.get(code, 0) * 2 > letters:
            return code
    words = [word.casefold() for word in _WORD.findall(straighten_apostrophes(text))]
    if _english(text, words, evidence):
        return "en"
    latin = [(found, code) for code, found in evidence.items() if code not in _SCRIPTS]
    other, code = max(latin, default=(0, ""))
    english_words = any(word in _ENGLISH for word in words)
    return code if other >= _LATIN_WORDS and not english_words else None


# A line of this many words or fewer is a word or two any chat uses ("yes", "Lol", "Good
# morning!!"); "What is entropy?" asks a question of its own.
_CHAT_WORDS = 2


def _words_in(text: str) -> int:
    """Words split at spaces: Devanagari's vowel signs are no \\w, and "धन्यवाद" is one word."""
    return sum(any(char.isalpha() for char in token) for token in without_fences(text, " ").split())


def _names_a_language(*texts: str | None) -> bool:
    return any(
        isinstance(text, str) and _LANGUAGE_NAME.search(unify_devanagari(text)) for text in texts
    )


def _named_codes(text: str) -> set[str]:
    """The languages ``text`` chooses for the reply (``_REPLY_CHOICE``), by app language code
    ("other" for one the app does not speak)."""
    named: set[str] = set()
    for found in _REPLY_CHOICE.finditer(unify_devanagari(text)):
        codes = {code for code, names in _NAMED.items() if names.search(found.group(0))}
        named |= codes or {"other"}
    return named


def _newest_named(query: str, earlier: Sequence[str]) -> set[str]:
    """The languages the newest line choosing any chooses: the message, else the newest of
    the user's lines before it; empty when none does."""
    for text in (query, *reversed(earlier)):
        if named := _named_codes(text):
            return named
    return set()


def _instructions_name_a_language(instructions: Any) -> bool:
    if not isinstance(instructions, str):
        return False
    return bool(_names_a_language(instructions) or _LANGUAGE_WORD.search(instructions))


def message_reply_language(
    query: str, prior: Sequence[tuple[str, str]], instructions: Any
) -> str | None:
    """The language the reply to ``query`` follows when the message alone decides it: its
    own, when it is plainly one of the app's languages and nothing names one (the message, the
    chat, the custom instructions) or asks for a translation; else None. A word or two any
    chat uses ("yes") after a user line in another language is None too: the conversation's
    language holds."""
    earlier = [text for role, text in prior if role == "user"]
    if _instructions_name_a_language(instructions) or _TRANSLATE.search(unify_devanagari(query)):
        return None
    found = _plainly(query)
    # A language named in the chat is the user's choice, unless the newest line choosing one
    # chooses the message's own: "Back to English", then an English line, is English (an
    # English follow-up got the earlier Amharic turns' headings, student chat QA, 2026-12-17).
    if _names_a_language(query, *earlier) and _newest_named(query, earlier) != {found}:
        return None
    if found is None or _words_in(query) > _CHAT_WORDS or says_it_missed_in_english(query):
        return found
    # "yes" after a Spanish line: a word or two any chat uses is no language of its own, and
    # the conversation's holds (sofia#150 got English). The conversation's language is the
    # newest user line long enough to have one ("yes", "thanks" and "45 g" have none; a
    # caller's window may end on the turn's own line). "What?", English words that say the
    # reply was missed, keep asking for English (``reply_missed``).
    before = next((text for text in reversed(earlier) if _words_in(text) > _CHAT_WORDS), None)
    return None if before is not None and _another_language(before, found) else found


# Below this share of English's common words, a line with marks or words English does not
# write is in another language: sofia's Spanish lines hold 0-5 %, an English line with a
# "résumé" or a "café" in it 20 % and more (review of #2873).
_FOREIGN_SHARE = 0.1


def _another_language(text: str, code: str) -> bool:
    """``text`` is plainly in a language other than ``code``, or, for English, writes marks or
    words English does not and few of its common words ("me piden preparar … una
    solución")."""
    found = _plainly(text)
    if found is not None:
        return found != code
    if code != "en" or not (_NOT_ENGLISH_MARK.search(text) or language_evidence(text)):
        return False
    words = [word.casefold() for word in _WORD.findall(straighten_apostrophes(text))]
    common = sum(word in _ENGLISH for word in words)
    return common < _FOREIGN_SHARE * len(words)


def reply_language_hint(
    query: str, prior: Sequence[tuple[str, str]], instructions: Any
) -> str | None:
    """'Write this reply in English …' when the message is plainly in one of the app's
    languages, the app's own or another: the message's language comes before a saved memory
    or an earlier reply. Said only for the app's language until 2026-12-18, when an Amharic
    voice question in an English app was answered half in English (live talk on the S23)."""
    code = message_reply_language(query, prior, instructions)
    name = LOCALE_NAMES.get(code or "")
    if name is None:
        return None
    return (
        f"Write this reply in {name}, the language of the user's message, whatever a saved "
        "memory or an earlier reply says."
    )


def allows_english_lesson(
    query: str, prior: Sequence[tuple[str, str]], instructions: Any, locale: str | None
) -> bool:
    """Defer to the model when an English-only card would override the reply language."""
    if unreadable(query, locale):
        return False
    earlier = [line for role, line in prior if role == "user"]
    if _instructions_name_a_language(instructions) or _TRANSLATE.search(unify_devanagari(query)):
        return False
    named = _newest_named(query, earlier)
    if named:
        return named == {"en"}
    before = next((line for line in reversed(earlier) if _words_in(line)), "")
    return line_language(query, locale, before) == "en"


def plain_language(text: str) -> str | None:
    """The app language ``text`` is plainly written in, or None."""
    return _plainly(text)


def line_language(text: str, locale: Any, reply: str = "") -> str:
    """The language of a line the server adds to the reply to ``text``: the message's own
    when it is plainly one of the app's languages (the reply follows it), else the reply's
    (``reply``, when the caller has it), else the app's.

    A Spanish app asked in English got an English answer with a Spanish line under it; a
    Spanish chat's "dibújalo", one word, too few to read, got "I couldn't draw this diagram."
    over a Spanish reply (QA chat, 2026-12-12).
    """
    found = _plainly(text) or (_plainly(reply) if reply.strip() else None)
    return found or normalize_locale_code(locale if isinstance(locale, str) else None)
