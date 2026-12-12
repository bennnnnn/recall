"""Word-overlap relevance for memory when no embedding answers.

A fact with no vector yet, or a turn whose query embed timed out, is matched by
the words it shares with the question. A match needs a real word in common:
"how should I structure auth" never pulls in "User plays chess".

A word is any script's: "ቡና" (coffee) and "café" are words, which an a-z reading dropped,
so an Amharic store matched nothing when the embedding failed (memory audit, 2026-12-11).
A Latin word needs four letters; a word in a syllabic or other script, whose every letter is a
syllable, two.
"""

from __future__ import annotations

import unicodedata

from app.modules.memory.ops import normalize_memory_text

# A word: a letter or digit, then letters, digits, combining marks, "+" or "#". Hindi's vowel
# signs and virama are marks, and \w alone split "क्रिकेट" at each of them (review of #3012).
_WORD_TAIL = frozenset("+#")


def _words(text: str) -> list[str]:
    """The words of ``text``. A Latin word ends where another script starts: "React를" and
    "我想学Python" hold "react" and "python", as the English facts say them (review of #3012)."""
    words: list[str] = []
    start: int | None = None
    latin = False
    for index, char in enumerate(text):
        kind = unicodedata.category(char)[0]
        in_word = kind in "LNM" or char in _WORD_TAIL
        if start is not None and (not in_word or (kind == "L" and _latin(char) != latin)):
            words.append(text[start:index])
            start = None
        if start is None and kind in "LN":
            start, latin = index, _latin(char)
    if start is not None:
        words.append(text[start:])
    return words


_MIN_TERM_CHARS = 4
# A syllabic script's letter is a syllable, so its words are short: Ethiopic ("ቡና", coffee),
# Hangul, kana and Han. An alphabet's word needs four letters, as a Latin one does: two let
# "по" and "как" match (review of #3012).
_MIN_SYLLABIC_CHARS = 2
_SYLLABIC = (
    (0x1200, 0x139F),
    (0x1100, 0x11FF),
    (0x3040, 0x30FF),
    (0x3400, 0x9FFF),
    (0xAC00, 0xD7AF),
)


def _syllabic(word: str) -> bool:
    return any(low <= ord(word[0]) <= high for low, high in _SYLLABIC)


# Question and filler words: shared, they say nothing about the topic.
_STOP_TERMS = frozenset(
    {
        "what",
        "whats",
        "which",
        "where",
        "when",
        "who",
        "whom",
        "whose",
        "why",
        "how",
        "should",
        "would",
        "could",
        "about",
        "with",
        "have",
        "your",
        "yours",
        "that",
        "this",
        "these",
        "those",
        "there",
        "their",
        "they",
        "them",
        "from",
        "into",
        "onto",
        "like",
        "just",
        "some",
        "more",
        "most",
        "best",
        "good",
        "know",
        "does",
        "tell",
        "please",
        "want",
        "need",
        "make",
        "help",
        "give",
        "really",
        "thing",
        "things",
        "user",
        "users",
        "also",
        "been",
        "being",
        "were",
        "will",
        "than",
        "then",
        "very",
        "much",
        "many",
        "each",
        "every",
        "here",
        "over",
        "only",
        "other",
        "same",
        "such",
        "still",
        "even",
        "again",
        "today",
        "right",
        "think",
        "maybe",
        "sure",
        "okay",
    }
)


def terms(text: str | None) -> set[str]:
    """Topic words of ``text``: four letters or more (two in a syllabic script), an English
    plural folded, no English filler."""
    found: set[str] = set()
    # Composed: "tiếng" as one letter a sound, not "e" and two marks (review of #3012).
    for raw in _words(unicodedata.normalize("NFC", normalize_memory_text(text or ""))):
        word = raw.casefold()
        if _unspaced(word):
            # Chinese and Japanese write a clause with no spaces: its character pairs are its
            # terms, so "我想学数学" and a fact holding "数学" share one (review of #3012).
            found.update(word[i : i + 2] for i in range(max(1, len(word) - 1)))
            continue
        if not _latin(word):
            least = _MIN_SYLLABIC_CHARS if _syllabic(word) else _MIN_TERM_CHARS
            if len(word) >= least:
                found.add(word)
            continue
        if len(word) > _MIN_TERM_CHARS and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        if len(word) >= _MIN_TERM_CHARS and word not in _STOP_TERMS:
            found.add(word)
    return found


def _latin(word: str) -> bool:
    """Written in Latin letters (accents included, Vietnamese's "ố" and "ệ" too) or digits:
    "café", "chess", "2fa", "tiếng"."""
    return all(char < "\u0250" or "\u1e00" <= char <= "\u1eff" for char in word)


def _unspaced(word: str) -> bool:
    """Han or kana: a script written with no spaces between words."""
    return 0x3040 <= ord(word[0]) <= 0x30FF or 0x3400 <= ord(word[0]) <= 0x9FFF


def overlap(query_terms: set[str], text: str | None) -> int:
    """How many topic words ``text`` shares with the question."""
    if not query_terms:
        return 0
    return len(query_terms & terms(text))
