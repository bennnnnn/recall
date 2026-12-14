"""A card that holds a sentence about money, laid out as its bold line instead.

A card shows one result, drawn as maths. A model asked to lay a conversion out as working
ended it on a sentence in its card: "About $4.76B per year**, **$396.8M per month, or $13.05M
per day." (the owner's chat, 2026-12-13). Drawn as maths, its dollar signs read as maths
delimiters, the amounts went italic ("4.76*B*") and its bold marks showed as text. A sentence
with an amount of money in it is no card: it stays under its Answer heading as one bold line,
where the reply's prose shows money as money. A card of values ("x = 4", "12\\,\\text{cm}^2",
"\\$12.50", "\\text{Total} = $800") is untouched. It runs after the practice offer, which
reads the card.
"""

from __future__ import annotations

import re

from app.modules.chat.worked.card_walk import answer_cards
from app.services.stem.answer_fence import ANSWER_HEADER_LINES, VERIFIED_ANSWER_MARKER

# An amount of money written with its sign: "$4.76B", "$ 80", never an escaped "\$" nor the
# opening sign of inline maths ("$5$ hours", "$20$ meters per second").
_MONEY = re.compile(r"(?<![\\\w])\$\s?\d[\d,.]*(?![\d,.]*\$)")
# A word of three letters or more, in any script: "About", "per", "в месяц".
_WORD = re.compile(r"[^\W\d_]{3,}")
# A TeX command ("\text{per month}"): such a card is maths written out, and stays one.
_COMMAND = re.compile(r"\\[A-Za-z]+")
_SENTENCE_WORDS = 3


def money_sentence_cards(text: str) -> str:
    """``text`` with each card that holds a sentence about money as a bold line."""
    pieces: list[str] = []
    last = 0
    for card in answer_cards(text):
        body = card.body(text)
        if VERIFIED_ANSWER_MARKER in body:
            continue
        lines = [
            line.strip()
            for line in body.split("\n")
            if line.strip() and line.strip() not in ANSWER_HEADER_LINES
        ]
        sentence = "; ".join(lines)
        if (
            not _MONEY.search(sentence)
            or _COMMAND.search(sentence)
            or len(_WORD.findall(sentence)) < _SENTENCE_WORDS
        ):
            continue
        plain = " ".join(sentence.replace("**", "").split()).replace(".;", ";")
        pieces += [text[last : card.fence.start], f"**{plain}**\n"]
        last = card.fence.end
    return "".join([*pieces, text[last:]]) if pieces else text
