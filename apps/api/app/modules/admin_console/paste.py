"""What the owner pastes into a lookup: what it was pasted inside or ends a sentence with is not
part of it. A link id's alphabet is ``-``, ``_``, letters and digits, so a link loses any other
mark at either end (``trimmed``). An address may start with marks of its own (``+tag@``,
``~x@``) and end on a domain literal's ``]``, so it loses only a mail client's wrapping at the
start and that or a sentence's punctuation at the end (``address_trimmed``)."""

from __future__ import annotations

import unicodedata


def _around(char: str) -> bool:
    """What a link is pasted inside or ends a sentence with: any space (a non-breaking one
    included), punctuation (brackets, an email's curly quotes, a full stop, a comma) or symbol
    (``<>``), but the ``-`` and ``_`` of a link id's alphabet (``sharing.is_share_id``). An
    address keeps marks of its own: ``address_trimmed``."""
    return char.isspace() or (unicodedata.category(char)[0] in "PS" and char not in "-_")


def trimmed(text: str) -> str:
    """``text`` without what it was pasted inside or ended with, at either end."""
    start, end = 0, len(text)
    while start < end and _around(text[start]):
        start += 1
    while end > start and _around(text[end - 1]):
        end -= 1
    return text[start:end]


# What a mail client or a sentence wraps an address in when it is copied: quotes (straight,
# curly, low ones, double and single guillemets, corner brackets), brackets (full-width ones
# too) and a space (a non-breaking or an ideographic one).
_ADDRESS_WRAP = (
    "\"'\u201c\u201d\u201e\u2018\u2019\u201a<>() \t\r\n\u00a0"
    "\u00ab\u00bb\u2039\u203a\u300c\u300d\u300e\u300f\u3008\u3009\uff08\uff09\u3000"
)


def _after_address(char: str) -> bool:
    """What follows an address copied from a sentence: any space, punctuation or symbol (a
    closing quote, a full stop in any script: ``.`` ``。`` ``।`` ``።``, an ellipsis), but a domain
    literal's ``]``, which ends the address itself."""
    return char.isspace() or (unicodedata.category(char)[0] in "PS" and char != "]")


def address_trimmed(text: str) -> str:
    """``text`` without a mail client's wrapping before it, nor what wraps or ends a sentence
    after it; never a mark an address may start with, nor a domain literal's ``]``."""
    start, end = len(text) - len(text.lstrip(_ADDRESS_WRAP)), len(text)
    while end > start and _after_address(text[end - 1]):
        end -= 1
    return text[start:end]
