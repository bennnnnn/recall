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
    words: list[str] = []
    start: int | None = None
    for index, char in enumerate(text):
        kind = unicodedata.category(char)[0]
        if start is None:
            if kind in "LN":
                start = index
        elif kind not in "LNM" and char not in _WORD_TAIL:
            words.append(text[start:index])
            start = None
    if start is not None:
        words.append(text[start:])
    return words


_MIN_TERM_CHARS = 4
_MIN_OTHER_SCRIPT_CHARS = 2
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
    """Topic words of ``text``: four letters or more, plural folded, no filler."""
    found: set[str] = set()
    for raw in _words(normalize_memory_text(text or "")):
        word = raw.casefold()
        if not _latin(word):
            if len(word) >= _MIN_OTHER_SCRIPT_CHARS:
                found.add(word)
            continue
        if len(word) > _MIN_TERM_CHARS and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        if len(word) >= _MIN_TERM_CHARS and word not in _STOP_TERMS:
            found.add(word)
    return found


def _latin(word: str) -> bool:
    """Written in Latin letters (accents included) or digits: "café", "chess", "2fa"."""
    return all(char < "\u0250" for char in word)


def overlap(query_terms: set[str], text: str | None) -> int:
    """How many topic words ``text`` shares with the question."""
    if not query_terms:
        return 0
    return len(query_terms & terms(text))
