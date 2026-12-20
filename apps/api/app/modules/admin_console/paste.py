"""What the owner pastes into a lookup, read one way on every page: what it was pasted inside
or ends a sentence with is not part of it."""

from __future__ import annotations

import unicodedata


def _around(char: str) -> bool:
    """What a link or an address is pasted inside or ends a sentence with: any space (a
    non-breaking one included), punctuation (brackets, an email's curly quotes, a full stop, a
    comma) or symbol (``<>``), but the ``-`` and ``_`` of a link id's alphabet
    (``sharing.is_share_id``)."""
    return char.isspace() or (unicodedata.category(char)[0] in "PS" and char not in "-_")


def trimmed(text: str) -> str:
    """``text`` without what it was pasted inside or ended with, at either end."""
    start, end = 0, len(text)
    while start < end and _around(text[start]):
        start += 1
    while end > start and _around(text[end - 1]):
        end -= 1
    return text[start:end]
