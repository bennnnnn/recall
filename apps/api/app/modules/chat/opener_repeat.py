"""A reply opens its own way: an exclamation the last reply opened with is named beside the message.

"wow my code finally compiled on the first try" got "HAHA okay, one clean compile…", and the
next line "HAHA the fall from genius…" (QA chat, 2026-12-11): once a reply opened on a laugh,
the next copied it. As with a repeated emoji (``emoji_repeat``), the owner's way is to tell
the model, never to cut: when the last reply opened with an exclamation, the note beside the
message names it and the reply opens another way.

Only an exclamation counts: a word in capitals ("HAHA", "LOL"), a laugh ("haha", "hehe") or a
word followed by "!" ("Ugh!"). A reply opening "I", "The" or "Here's" is no habit to name.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

# The first word of a reply, after any emoji or punctuation, and what follows it.
_FIRST = re.compile(r"^[^\w]*(?P<word>[A-Za-z]+)(?P<after>[!,.]?)")
_LAUGH = re.compile(r"(?:ha|he|hi|ho){2,}h?|lo+l|lmao|lmfao|rofl", re.IGNORECASE)
_NOTE_LEAD = "Your last reply opened with "
_NOTE_ASK = "Open this one another way."


def _exclaims(word: str, after: str) -> bool:
    """An exclamation of three letters or more: in capitals, a laugh, or a word and "!"."""
    if len(word) < 3:
        # "Hi!" opens a greeting, no habit.
        return False
    return word.isupper() or bool(_LAUGH.fullmatch(word)) or after == "!"


def opener(reply: str) -> str | None:
    """The exclamation ``reply`` opens with, or None."""
    first = _FIRST.match(reply.lstrip())
    if first is None or not _exclaims(first["word"], first["after"]):
        return None
    return first["word"]


def repeated_opener_note(pairs: Sequence[tuple[str, str]]) -> str | None:
    """The note naming the exclamation the last reply in ``pairs`` (``(role, content)``,
    oldest first) opened with; None when it opened with none."""
    last = next((content for role, content in reversed(pairs) if role == "assistant"), None)
    word = opener(last) if last else None
    return f'{_NOTE_LEAD}"{word}". {_NOTE_ASK}' if word else None
