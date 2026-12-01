"""A web search sends what the conversation says, never what memory knows about the user.

The reply's model reads the user's saved facts, and wrote them into the query it sent
the search provider: "peanut-free hiking snacks Denver" for "good snacks for a hike?",
from an allergy and a home the user never mentioned in the chat (pre-launch review). The
tool's description forbids it (``tool.WebSearchAdapter.describe``); this holds the query
to it. A word of a saved fact that no user line of the conversation has is taken out
before the query leaves the server; the user's own words always stay.

Pure text, no IO. The turn's own words include the phone's location when it sent one.
Live talk's web search passes no saved facts yet (its instructions do carry the memory
block), so a live talk query is sent as the model wrote it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

# A query is at most 500 characters (``WebSearchToolInput``); the user's own line stands in
# for an emptied one, cut to fit.
_OWN_LINE_CHARS = 400
_WORD = re.compile("[^\\W_]+(?:['\u2019][^\\W_]+)*", re.UNICODE)
# Words a fact is written with ("User works as a nurse"), and those too common to tell
# anything about the user: never taken out of a query.
_PLAIN = frozenset(
    {
        "a",
        "about",
        "after",
        "also",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "before",
        "best",
        "but",
        "by",
        "can",
        "currently",
        "does",
        "for",
        "from",
        "goes",
        "good",
        "has",
        "have",
        "her",
        "his",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "like",
        "likes",
        "lives",
        "loves",
        "more",
        "most",
        "near",
        "new",
        "not",
        "now",
        "of",
        "on",
        "or",
        "over",
        "prefers",
        "said",
        "since",
        "some",
        "the",
        "their",
        "them",
        "they",
        "this",
        "to",
        "uses",
        "user",
        "very",
        "wants",
        "was",
        "what",
        "when",
        "where",
        "who",
        "why",
        "with",
        "works",
        "would",
        "year",
        "years",
    }
)


def _key(word: str) -> str:
    """A word as compared: folded, without a possessive or a plural's last s."""
    folded = word.casefold().replace("\u2019", "'")
    if folded.endswith("'s"):
        folded = folded[:-2]
    if len(folded) > 3 and folded.endswith("s") and not folded.endswith("ss"):
        folded = folded[:-1]
    return folded


def _keys(texts: Iterable[str]) -> set[str]:
    return {_key(match.group()) for text in texts for match in _WORD.finditer(text)}


# Measured on the search-need corpus with a saved memory (``search_need_eval --memory``):
# a fact's "St." took the street out of an address and its "lives" the word "live" out of
# "live weather"; neither said anything of the user.
_PLAIN_KEYS = frozenset(_key(word) for word in _PLAIN)
_SHORTEST = 3


def _telling(key: str) -> bool:
    """A word that can say something of the user: not plain, not a bare number or a short
    abbreviation ("St", "7")."""
    return len(key) >= _SHORTEST and not key.isdigit() and key not in _PLAIN_KEYS


def without_saved_facts(query: str, facts: Iterable[str], said: Iterable[str]) -> str:
    """``query`` without the words that only saved memory holds: each word of a saved fact
    (``facts``) that no user line of the conversation (``said``) has. The rest keeps its
    order; a query left with nothing is the user's own last line (``said``'s first)."""
    said = list(said)
    private = {key for key in _keys(facts) - _keys(said) if _telling(key)}
    if not private:
        return query
    kept = _WORD.sub(lambda match: "" if _key(match.group()) in private else match.group(), query)
    cleaned = " ".join(kept.split()).strip(" ,;:-")
    if not _WORD.search(cleaned):
        own = next((line.strip() for line in said if line.strip()), query)
        return own[:_OWN_LINE_CHARS]
    return cleaned
