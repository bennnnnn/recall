"""A worked reply the server's reading disagrees with: a second reading settles it.

The owner's rule keeps a worked answer over a server value its working contradicts: a
reading can be the wrong one (a rocket's weight left out, 2026-11-26). Alone, the rule hid a
wrong reply behind a right reading: a crowbar's 9900 N, its arms swapped, stood under the
server's 81.8 N, and nothing said so (physics round, 2026-12-17). So a disagreement is never
silent. A second reader, independent of the first and of the reply's model (another
company's, ``services.formal.second``), reads the question, and the server solves it:

- it sides with the server on every contested card: the reply's working goes and the
  server's takes its place (``formal_workout``), under one line saying it was worked out again
  from the question, when that working answers every card the reply ends a part on and fits
  the chat's terms (``formal_workout.rebuild_fits``); else the reply stands, unchecked;
- it sides with the reply: the reply stands;
- anything else (no reading in time, a third value, the cards split): the reply stands,
  unchecked, and nothing is marked verified.

The server's working replaces the reply whole, never a card under working that contradicts
it: no server value is stamped over a working (owner's rule).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Literal

from app.core.config import Settings
from app.modules.chat.worked.card_walk import answer_cards
from app.modules.chat.worked.formal_cards import ReplyCard, agrees
from app.modules.chat.worked.formal_pairs import unit_kind
from app.modules.chat.worked.formal_workout import formal_workout, rebuild_fits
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
    if second is None or not contested:
        return "undecided"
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


async def settled(
    formal: SubjectFormal,
    answer: FormalAnswer,
    contested: Sequence[tuple[ReplyCard, FormalValue]],
    *,
    question: str,
    reply: str,
    settings: Settings,
    asked: Precision,
    line: str,
    signed: bool = False,
) -> str | None:
    """The reply rebuilt from the server's working when a second reading sides with the
    server and the working answers all the reply did; None when the reply stands."""
    if not rebuild_fits(answer, question, reply):
        logger.info("formal answer: a worked card disagrees; no working to put in its place")
        return None
    if sum(1 for _ in answer_cards(reply)) > len(answer.values):
        logger.info("formal answer: a worked card disagrees; the server answers less")
        return None
    side = side_of(await formal.second(question, settings), contested, asked, signed=signed)
    logger.info("formal answer: a worked card disagrees; the second reading: %s", side)
    if side != "server":
        return None
    return f"{line}\n\n{formal_workout(answer, asked)}"
