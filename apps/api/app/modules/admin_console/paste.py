"""What the owner pastes into a lookup: what it was pasted inside or ends a sentence with is not
part of it. A link id's alphabet is ``-``, ``_``, letters and digits, so a link loses any other
mark at either end (``trimmed``). An address may start with marks of its own (``+tag@``,
``~x@``) and end on a domain literal's ``]``, so it loses only a mail client's wrapping at the
start and that or a sentence's punctuation at the end (``address_trimmed``)."""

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


# What a mail client wraps an address in when it is copied: quotes, brackets, a space.
_ADDRESS_WRAP = "\"'\u201c\u201d\u2018\u2019<>() \t\r\n\u00a0"
# What a sentence ends on after an address copied from it.
_SENTENCE_END = ".,;:!?"


def address_trimmed(text: str) -> str:
    """``text`` without a mail client's wrapping at either end, nor a sentence's punctuation
    after it; never a mark an address may start with, nor a domain literal's ``]``."""
    return text.lstrip(_ADDRESS_WRAP).rstrip(_ADDRESS_WRAP + _SENTENCE_END)
