"""Checks for automatic names only. A manual rename can be any valid stored title."""

import re

from app.modules.turn_reading.readable import (
    has_english_word,
    has_other_language_word,
    in_other_script,
    other_language,
    other_scripts,
)

_GREETING = re.compile(r"^(?:hello|hi|hey|good morning|good evening)[!,.\s]+", re.I)
_HELP = re.compile(
    r"^(?:(?:can|could|would) (?:you|u) )?(?:please )?"
    r"(?:(?:i (?:need|want) (?:some )?)?help(?: me)?(?: (?:with|on))?|"
    r"i have (?:a|one) question(?: about)?)\b[ ,:]*",
    re.I,
)
_VAGUE = re.compile(
    r"(?:(?:my |this |a )?(?:homework|assignment|question|problem|something)|"
    r"(?:homework|assignment|general|study) help|please|out|this|"
    r"(?:can|could|may) i ask (?:you )?(?:something|a question))",
    re.I,
)
_GENERIC = re.compile(
    r"(?:(?:homework|assignment|math|general|study|photo|image|file|document|user) "
    r"(?:help|question|inquiry|request|assistance|analysis|upload)|"
    r"help(?: request)?|small talk|question|answer|no (?:real )?solutions?|"
    r"(?:math )?problem (?:not found|solving)|no (?:math )?problem found)",
    re.I,
)
_RESULT = re.compile(r"(?:[a-z]\s*=\s*)?[-+\u2212]?\d+(?:[./]\d+)?%?", re.I)
_LABEL = re.compile(r"^(?:(?:chat )?title|answer|result|solution)\s*[:\uff1a]", re.I)
_VERDICT = re.compile(r"\b(?:has no (?:real )?solutions?|wins?|won|beats?|defeated)\b", re.I)
_COPULA = re.compile(r"\b(?:is|was|are|were)\b", re.I)


def subject_words(words: str) -> str:
    """Remove an introductory greeting and request for help without changing the subject."""
    words = _GREETING.sub("", words)
    return _HELP.sub("", words).strip()


def vague_request(words: str) -> bool:
    subject = subject_words(words.rstrip("?!., "))
    return not subject or bool(_VAGUE.fullmatch(subject))


def has_language(words: str) -> bool:
    return bool(re.search(r"[^\W\d_]{2}", words))


def language_conflict(title: str, words: str) -> bool:
    """Use the message when it has language. A bare equation or photo has none."""
    if not has_language(words):
        return False
    if in_other_script(words):
        return not in_other_script(title) or other_scripts(words).isdisjoint(other_scripts(title))
    if in_other_script(title):
        return True
    # Stronger evidence than a loanword or a name such as "Las Vegas".
    return (
        has_english_word(words)
        and not has_other_language_word(words)
        and other_language(title[:1].lower() + title[1:])
    )


def poor_title(title: str, words: str) -> bool:
    if _LABEL.match(title) or _GENERIC.fullmatch(title) or len(title.split()) > 10:
        return True
    # A request for one named concept should still identify it in history. Avoid a
    # general overlap rule, which would discard paraphrases of longer questions.
    topic = re.fullmatch(r"(?:explain|define|what is) ([a-z]{5,})[.?]?", subject_words(words), re.I)
    if topic and topic[1].casefold()[:5] not in title.casefold():
        return True
    if _RESULT.fullmatch(title) and title.replace(" ", "") != words.replace(" ", ""):
        return True
    if _VERDICT.search(title) and not _VERDICT.search(words):
        return True
    if re.match(r"^(?:who|what|where) (?:is|was|are|were)\b", words, re.I):
        if _COPULA.search(title) and not re.match(r"^(?:who|what|where)\b", title, re.I):
            return True
    return language_conflict(title, words)
