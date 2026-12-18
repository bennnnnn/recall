"""Each server value paired with the reply card that answers its part (``formal_cards``):
by the part's letter, else within each kind of quantity, one with one or several by the
names the cards give their values; never by order."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from app.services.formal.answer import FormalValue

if TYPE_CHECKING:
    from app.modules.chat.worked.formal_cards import ReplyCard

logger = logging.getLogger(__name__)


def unit_kind(unit: str) -> Any | None:
    """The unit's kind of quantity (pint's dimensionality); None for a unit pint cannot read."""
    from app.services.formal.maths import as_quantity

    try:
        return as_quantity(1.0, unit).dimensionality
    except Exception as exc:  # pint: a unit it cannot read, so no kind to pair by
        logger.info("formal answer: a card's unit not read (%s)", type(exc).__name__)
        return None


def pairs(
    cards: list[ReplyCard], values: Sequence[FormalValue], *, every_card: int | None = None
) -> list[tuple[ReplyCard, FormalValue]]:
    """Each server value with the card that answers its part: by letter when both name
    parts and every lettered pair is of one kind, then the values no letter paired among
    the cards left, by kind, when they are as many: one with one, several by the cards' own
    names. A reply that letters its parts its own way (a part asked in words left out, so
    (b) is the resistance the setup calls (c)) pairs that part by kind (Claude on #2501)."""
    lettered = _by_letter(cards, values) or []
    paired_cards = {id(card) for card, _ in lettered}
    paired_values = {id(value) for _, value in lettered}
    rest = [value for value in values if id(value) not in paired_values]
    if not rest:
        return lettered
    left = [card for card in cards if id(card) not in paired_cards]
    # The cards a letter paired are no longer in play: what is left is counted alone.
    unpaired = None if every_card is None else every_card - len(paired_cards)
    return lettered + _by_kind(left, rest, every_card=unpaired)


def _by_kind(
    cards: list[ReplyCard], values: Sequence[FormalValue], *, every_card: int | None = None
) -> list[tuple[ReplyCard, FormalValue]]:
    """The cards and values of each kind, when they are as many: one with one, several by
    the cards' own names (``_by_label``). ``every_card``: the reply's answer cards, those
    no card reader parsed included; one card is the answer alone only when it is the only
    one."""
    found: list[tuple[ReplyCard, FormalValue]] = []
    kinds = {str(unit_kind(value.unit)) for value in values}
    # A mean and a median carded (a) and (b), the mean's "\bar{x} = 79.80" no card the
    # reader parsed: the median's card was taken for the only one, and the server's mean
    # written into it, "M = 79.80" under working that reaches 85 (QA chat, 2026-12-12).
    only = len(cards) == 1 and (every_card is None or every_card <= 1)
    for kind in kinds:
        own = [value for value in values if str(unit_kind(value.unit)) == kind]
        of_kind = [card for card in cards if card.unit and str(unit_kind(card.unit)) == kind]
        alone = len(own) == 1 and only
        if not of_kind and alone and (not cards[0].unit or unit_kind(cards[0].unit) is None):
            # The card left its unit off, or names what it counts ("10 pencils").
            of_kind = cards
        if len(of_kind) == len(own) == 1:
            found.append((of_kind[0], own[0]))
        elif len(of_kind) == len(own):
            found += _by_label(of_kind, own)
    return found


# A Greek letter a card writes, by the name a setup's symbol spells it with.
_GREEK_NAMES = {
    "\u0394": "Delta", "\u03b1": "alpha", "\u03b2": "beta", "\u03b3": "gamma",
    "\u03b8": "theta", "\u03bb": "lambda", "\u03bc": "mu", "\u03c1": "rho",
    "\u03c3": "sigma", "\u03c4": "tau", "\u03b7": "eta", "\u03c9": "omega",
    "\u03c6": "phi", "\u03b5": "epsilon",
}  # fmt: skip


def plain_label(text: str) -> str:
    """A name as one key: "\\tau_{cw}", "τcw" and "tau_cw" alike."""
    spelled = "".join(_GREEK_NAMES.get(char, char) for char in text)
    return re.sub(r"[\s{}_\\]", "", spelled).lower()


# What makes a card's name a formula: an operation, a fraction or root, or a product
# ("2\\cdot n"). A digit before a letter is a subscript ("v_{2f}" reaches here as "v2f"), never
# a product: "2n" is no card label (``read_verified_value``; review of #3131).
# An operator: brackets and a hyphen between letters are a label's own ("v(max)", "P(A)",
# "x-coordinate" name the asked value, review of the change); "n-2" and "x - y" are sums.
_FORMULA = re.compile(
    r"[+*/^\u00b7\u00d7\u2212]|(?<![A-Za-z])-|-(?=\s*[\d\\])"
    r"|\\(?:cdot|times|frac|sqrt)\b"
)
# LaTeX that only lays a formula out: a break between names, never a name of its own.
_LAYOUT = re.compile(r"\\(?:frac|dfrac|sqrt|cdot|times|left|right|mathrm|text)\b|[{}()\\]")


def names_another(card_label: str, symbol: str) -> bool:
    """A card named by a formula in the value's symbol answers another quantity: with the
    server's n = 23, "n+2 = 25" is the third of three consecutive integers, not n. Paired by
    count alone, its 25 was "corrected" to 23 under the n+2 label (live STEM check,
    2026-12-18)."""
    own = plain_label(symbol)
    label = plain_label(card_label)
    if not own or label == own or not _FORMULA.search(card_label):
        return False
    # The symbol with a gloss in brackets names it: "Total (A+B)" is the total.
    if label.startswith(f"{own}("):
        return False
    # Each name the formula writes, its commands read as breaks: "\\frac{n}{2}" writes n.
    spelled = _LAYOUT.sub(" ", card_label)
    words = re.findall(r"[^\W\d]+\d*", plain_label_keep_spaces(spelled))
    return own in words


def plain_label_keep_spaces(text: str) -> str:
    """``plain_label``, but a space still parts two names."""
    return " ".join(plain_label(part) for part in text.split())


def _by_label(
    cards: list[ReplyCard], values: list[FormalValue]
) -> list[tuple[ReplyCard, FormalValue]]:
    """Several values of one kind (two tensions): each card with the value its own label
    names, never by order: "T_2 = 30 N" written first is not the first asked (review)."""
    named = {plain_label(value.symbol): value for value in values}
    return [
        (card, named[plain_label(card.label)])
        for card in cards
        if card.label and plain_label(card.label) in named
    ]


def _by_letter(
    cards: list[ReplyCard], values: Sequence[FormalValue]
) -> list[tuple[ReplyCard, FormalValue]] | None:
    if not (all(value.part for value in values) and any(card.letter for card in cards)):
        return None
    by_letter: dict[str, list[ReplyCard]] = {}
    for card in cards:
        by_letter.setdefault(card.letter, []).append(card)
    found = [
        (by_letter[value.part][0], value)
        for value in values
        if len(by_letter.get(value.part, [])) == 1
    ]
    if any(unit_kind(card.unit) != unit_kind(value.unit) for card, value in found if card.unit):
        return None
    return found
