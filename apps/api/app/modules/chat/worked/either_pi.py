"""A working on a question that states its own π is right on that π or on π itself.

"Use π = 3.14" asks the student to work with 3.14, and the tutor may still show π itself
beside it: "With π itself: A = π · 25 = 78.54" got "Check this step: … worked again, A =
78.50" (review of #2896). A line or a card is a slip only when it is wrong on both.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from app.modules.chat.worked.question_values import stated_pi
from app.modules.chat.worked.tex_arithmetic import pi_is_stated, taking_pi_as

if TYPE_CHECKING:
    from app.modules.chat.worked.working_chain import CardRead, Chain, Reading


def slips_on_both[T](
    read: Callable[[], list[T]], question: str, key: Callable[[T], Hashable]
) -> list[T]:
    """``read``'s slips on the question's own π (``question_values.stated_pi``) that π itself
    makes slips too."""
    with taking_pi_as(stated_pi(question)):
        return wrong_on_both(read(), on_pi_itself(read), key)


def reading_on_both(read: Callable[[], Reading], question: str) -> Reading:
    """``read_chains`` on the question's own π, held to π itself (``chains_on_both``)."""
    with taking_pi_as(stated_pi(question)):
        found, exact = read(), on_pi_itself(read)
    return found if exact is None else chains_on_both(found, exact)


def on_pi_itself[T](read: Callable[[], T]) -> T | None:
    """``read`` again with π itself, where π stands for the question's value; else None."""
    if not pi_is_stated():
        return None
    with taking_pi_as(math.pi):
        return read()


def wrong_on_both[T](
    found: Sequence[T], exact: Sequence[T] | None, key: Callable[[T], Hashable]
) -> list[T]:
    """The slips ``found`` on the question's π that ``exact``, the same read on π itself,
    finds too (all of them when π stands for itself)."""
    if exact is None:
        return list(found)
    also = {key(item) for item in exact}
    return [item for item in found if key(item) in also]


def chains_on_both(found: Reading, exact: Reading) -> Reading:
    """``read_chains`` on the question's own π, held to π itself: a chain that slips there and
    holds on π itself slips nowhere; a card is held to the reading of the two it agrees
    with ("A = 452.39" under "Use π = 3.14" is π itself's); a claim stands only in both."""
    exact_chains = {(chain.start, chain.name): chain for chain in exact.chains}
    held: dict[int, Chain] = {}
    for chain in found.chains:
        other = exact_chains.get((chain.start, chain.name))
        if _slips(chain) and other is not None and not _slips(other):
            held[id(chain)] = replace(chain, slip="", drift="", broken=False)
    chains = [held.get(id(chain), chain) for chain in found.chains]
    cards = [_card_on_both(card, held, exact_chains) for card in found.cards]
    claims = wrong_on_both(found.claims, exact.claims, lambda claim: (claim.left, claim.said))
    return replace(found, chains=chains, cards=cards, claims=claims)


def _card_on_both(
    card: CardRead, held: dict[int, Chain], exact: dict[tuple[int, str], Chain]
) -> CardRead:
    if card.chain is None:
        return card
    chain = held.get(id(card.chain), card.chain)
    other = exact.get((chain.start, chain.name))
    try:
        shown = float(card.number)
    except ValueError:
        shown = None
    if (
        other is not None
        and shown is not None
        and abs(other.value - shown) < abs(chain.value - shown)
    ):
        chain = other
    return card if chain is card.chain else replace(card, chain=chain)


def _slips(chain: Chain) -> bool:
    return bool(chain.slip or chain.drift or chain.broken)
