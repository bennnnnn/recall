"""Which contract a lesson's card answer gets: the next lesson, the same idea again, or the
reply's own judgement of a value none of the options is.

The 500-turn chat (2026-12-03): "172.16.8.224?", graded "Not quite", went straight to Lesson 3
(daniel#27), and "b", wrong, to Lesson 4 (aisha#4). The server grades a pick by the card's
key (``decided_turn._verdict``): one it grades wrong tries the idea again first; a value
that is none of the options may still mean the right one, which the reply judges, retrying
when it does not. Only the lesson's own card, the last of its reply, counts: a wrong warm-up
on the lesson before re-teaches nothing.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.modules.chat.decision.decider_read import OTHER_ANSWER
from app.modules.chat.prompt_constants.lesson_flow import (
    lesson_judge_contract,
    lesson_next_contract,
    lesson_retry_contract,
)
from app.modules.chat.quiz_cards import PracticeCard


def _graded(card: PracticeCard, pick: str, cards: Sequence[PracticeCard]) -> str | None:
    """ "wrong", "other" or "right" for one answer to the lesson's own card; None for any
    other card or one with no right option named."""
    # The lesson's own card by its words: a card keyed again to the server's option is still
    # that card (review of #2783).
    if card.right is None or card.answer is None or not cards or card.text != cards[-1].text:
        return None
    if pick == OTHER_ANSWER:
        return "other"
    index = ord(pick[:1] or "?") - ord("a")
    if not 0 <= index < len(card.options):
        return None
    return "right" if index == card.answer else "wrong"


def answer_contract(
    number: int,
    answered: Sequence[tuple[PracticeCard, str]],
    cards: Sequence[PracticeCard],
    *,
    words: bool = False,
    checked: bool = True,
) -> tuple[str, str]:
    """The prompt rule and the contract for a message that answers Lesson ``number``'s cards
    (``answered``, out of the last reply's ``cards``). ``checked``: the server confirms the
    key; one it cannot confirm is no grade to retry on, and the reply judges the answer on
    its card's note (``card_grading``; a retry beside a note saying so contradicted it, review of #2783)."""
    graded = _graded(*answered[0], cards) if len(answered) == 1 else None
    if graded is not None and not checked:
        return "read.lesson_judge", lesson_judge_contract(number, words=words, unchecked=True)
    if graded == "wrong":
        return "read.lesson_retry", lesson_retry_contract(number)
    if graded == "other":
        return "read.lesson_judge", lesson_judge_contract(number, words=words)
    return "read.lesson_next", lesson_next_contract(number, words=words)
