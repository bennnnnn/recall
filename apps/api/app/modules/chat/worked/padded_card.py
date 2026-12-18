"""A card that pads its working's rounding with zeros claims a place nobody worked out.

A kicked ball's angle was worked to "alpha = 14.9°" and carded 14.90° (live, 2026-12-18; Free and
Pro alike): the true angle is 14.93°. The working reaches the card, so the card stood
(``formal_cards.held_to_server``), and it is not the server's value, so it was not checked.

Such a card takes the server's digits at its own places, unchecked, when the server's value,
across the range its constants allow, rounds to the figures the card does know (14.9) and to
one set of digits at the card's places. No working is contradicted: the working never wrote
the padded zero (a working that does, "t = 2.40 s", keeps its card), and the card's known
figures stay as they were.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from app.services.stem.school_rounding import format_places, round_places


def padded_digits(written: str, server: Sequence[float], *, signed: bool) -> str | None:
    """The card's number ``written`` ("14.90") as the server's values write it at the card's
    places ("14.93"), when its trailing zeros are all it adds to the figures every value agrees
    on; None otherwise. ``signed``: a maths card's sign is its own; a physics card keeps the
    sign it wrote (an angle below the horizontal is the server's negative one)."""
    _whole, point, decimals = written.lstrip("-").partition(".")
    zeros = len(decimals) - len(decimals.rstrip("0"))
    if not point or not zeros or not server:
        return None
    places, known = len(decimals), len(decimals) - zeros
    card = Decimal(written)
    sign = -1 if card < 0 else 1
    values = [value if signed else sign * abs(value) for value in server]
    if any(round_places(value, known) != round_places(card, known) for value in values):
        return None
    shown = {format_places(value, places) for value in values}
    if len(shown) != 1:
        return None
    (digits,) = shown
    return None if digits == written else digits
