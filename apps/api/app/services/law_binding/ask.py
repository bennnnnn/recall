"""The asked part of a question: from its last question verb to the end of that sentence.

A binder reads the asked clause apart from the givens, so "find the speed" and "a speed of
3 m/s" are never the same phrase. A subject may add verbs of its own ("convert").
"""

from __future__ import annotations

import re

# A phrase naming the quantity itself ("how long"), not an ask before one.
# "how many" names the count that follows it, the way "how long" names a time.
# Asks that name their quantity themselves: the clause starts at them, not after.
SELF_NAMING = ("how long", "how far", "how fast", "how high", "how deep", "how many", "how tall")

ASK_VERBS = re.compile(
    r"\b(?:find|calculate|compute|determine|work\s+out|estimate|evaluate|"
    # "whats the deceleration": the apostrophe is often left out.
    r"what(?:s(?=\s))?|"
    # Asking by telling: "and tell me its final speed", "predict their final velocities".
    # "Tell me why" asks no quantity, "tell me how fast" asks by its "how fast", and "give me
    # an animation" (like "show me") asks for a picture.
    r"(?:tell|give)\s+(?:me|us)(?!\s+(?:why|how|whether|if|when|where|about|more|again)\b)"
    r"(?!\s+(?:an?\s+|the\s+)?(?:animation|picture|diagram|graph|sketch|drawing|simulation)"
    r"\b)|"
    r"predict|"
    r"how\s+(?:long|far|fast|high|deep|much|many|tall))\b",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"[?!]|\.(?:\s|$)")


def ask_clause(text: str, verbs: re.Pattern[str] = ASK_VERBS) -> str | None:
    """The last question's asked part: from its verb to the end of its sentence.

    "How long" and the like name the quantity themselves, so they are kept.
    None when the text asks nothing.
    """
    asks = list(verbs.finditer(text))
    if not asks:
        return None
    ask = asks[-1]
    end_match = _SENTENCE_END.search(text, _clause_start(ask))
    return text[_clause_start(ask) : end_match.start() if end_match else len(text)]


def ask_clauses(
    text: str,
    verbs: re.Pattern[str] = ASK_VERBS,
    self_naming: tuple[str, ...] = SELF_NAMING,
) -> tuple[tuple[int, str], ...]:
    """Every asked part, in order, with where each starts: from its verb to the next verb
    or the end of its sentence.

    "How high does it go and how long till it comes back down" asks twice; read from its
    last verb alone it asked only for the time.
    """
    asks = list(verbs.finditer(text))
    clauses: list[tuple[int, str]] = []
    for index, ask in enumerate(asks):
        start = _clause_start(ask, self_naming)
        end_match = _SENTENCE_END.search(text, start)
        end = end_match.start() if end_match else len(text)
        if index + 1 < len(asks):
            end = min(end, asks[index + 1].start())
        clauses.append((start, text[start:end]))
    return tuple(clauses)


def _clause_start(ask: re.Match[str], self_naming: tuple[str, ...] = SELF_NAMING) -> int:
    names_itself = re.sub(r"\s+", " ", ask.group().lower()).startswith(self_naming)
    return ask.start() if names_itself else ask.end()
