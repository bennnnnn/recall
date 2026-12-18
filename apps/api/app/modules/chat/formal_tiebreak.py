"""A worked reply the server's reading disagrees with: a second reading settles it.

The owner's rule keeps a worked answer over a server value its working contradicts: a
reading can be the wrong one (a rocket's weight left out, 2026-11-26). Alone, the rule hid a
wrong reply behind a right reading: a crowbar's 9900 N, its arms swapped, stood under the
server's 81.8 N, and nothing said so (physics round, 2026-12-17). So a disagreement is never
silent. A second reader, independent of the first and of the reply's model (a third
company's, ``services.formal.readers``), reads the question, and the server solves it; with
no such model on the lanes there is no second reading, and the reply stands, unchecked:

- it sides with the server on every contested card: the reply's working goes and the
  server's takes its place (``formal_workout``), under one line saying it was worked out again
  from the question. Only a reply the server may rebuild at all is asked (the one test
  ``formal_turn`` rebuilds by: what the question asks, its parts, the chat's terms), and only
  when every card the reply ends on pairs with a server value: a card the server's working
  does not answer is never deleted for one it does (review of #3119);
- it sides with the reply: the reply stands;
- anything else (no reading in time, a third value, the cards split, a second reading whose
  values break a relation the question states): the reply stands, unchecked, and nothing is
  marked verified.

The server's working replaces the reply whole, never a card under working that contradicts
it: no server value is stamped over a working (owner's rule).
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Sequence
from typing import Literal

from app.core.config import Settings
from app.modules.chat.worked.formal_cards import CONTESTED, ReplyCard, agrees, card_pairs
from app.modules.chat.worked.formal_pairs import unit_kind
from app.modules.chat.worked.formal_workout import formal_workout
from app.services.formal.answer import FormalAnswer, FormalValue
from app.services.stem.rounding_rule import Precision
from app.services.subjects.registry import SubjectFormal

logger = logging.getLogger(__name__)

Side = Literal["server", "reply", "undecided"]


def _same_ask(values: Sequence[FormalValue], value: FormalValue) -> FormalValue | None:
    """The second reading's value for the part and kind ``value`` answers; None unless one."""
    kind = str(unit_kind(value.unit))
    found = [v for v in values if v.part == value.part and str(unit_kind(v.unit)) == kind]
    return found[0] if len(found) == 1 else None


def _as_card(value: FormalValue) -> ReplyCard:
    """The server's value read as a card, so it is compared as the reply's card is."""
    return ReplyCard("", 0, 0, value.value, value.unit, None)


def side_of(
    second: FormalAnswer | None,
    contested: Sequence[tuple[ReplyCard, FormalValue]],
    asked: Precision,
    *,
    signed: bool = False,
) -> Side:
    """Whom the second reading sides with on every contested card: its value is the reply's
    card's, or the first reading's, by the same comparison a card is held to (``agrees``)."""
    if second is None or second.conflicts or not contested:
        return "undecided"  # a reading whose own values contradict the question settles nothing
    sides: set[Side] = set()
    for card, value in contested:
        other = _same_ask(second.values, value)
        if other is None:
            return "undecided"
        if agrees(card, other, asked, signed=signed):
            sides.add("reply")
        elif agrees(_as_card(value), other, signed=signed):
            sides.add("server")
        else:
            return "undecided"
    return sides.pop() if len(sides) == 1 else "undecided"


def _answers_every_card(reply: str, values: Sequence[FormalValue]) -> bool:
    """Each card the reply ends on is one a server value answers: paired with it, or left over
    with a value of its own kind left over too (the crowbar's mechanical advantage). A card of
    a kind no value is ("a" beside a server's "v") is never deleted by a rebuild."""
    cards, paired, every_card = card_pairs(reply, values)
    if len(cards) != every_card:
        return False
    taken = {id(card) for card, _ in paired}
    kinds = Counter(str(unit_kind(value.unit)) for value in values)
    kinds.subtract(str(unit_kind(value.unit)) for _, value in paired)
    kinds.subtract(str(unit_kind(card.unit)) for card in cards if id(card) not in taken)
    return all(count >= 0 for count in kinds.values())


async def settled(
    formal: SubjectFormal,
    answer: FormalAnswer,
    cards: Sequence[tuple[ReplyCard, FormalValue, str]],
    *,
    question: str,
    reply: str,
    settings: Settings,
    reader: str,
    wait: float,
    asked: Precision,
    line: str,
    signed: bool = False,
    answer_only: bool = False,
) -> str | None:
    """The reply rebuilt from the server's working when a second reading sides with the
    server on its contested cards (``cards``, as ``formal_cards.judged`` judged them) and
    every card pairs with a server value; None when the reply stands. ``reader``: the second
    reader, of a company neither the reply's nor the first reader's
    (``formal.readers.tiebreak_reader``), given ``wait`` seconds. The caller asks only for a
    reply it may rebuild (``formal_turn``)."""
    contested = [(card, value) for card, value, held in cards if held == CONTESTED]
    if not contested:
        return None
    if not _answers_every_card(reply, answer.values):
        logger.info("formal answer: a worked card disagrees; a card the server does not answer")
        return None
    second = await formal.second(question, settings, model_alias=reader, wait=wait)
    side = side_of(second, contested, asked, signed=signed)
    logger.info("formal answer: a worked card disagrees; the second reading: %s", side)
    if side != "server":
        return None
    return f"{line}\n\n{formal_workout(answer, asked, answer_only=answer_only)}"
