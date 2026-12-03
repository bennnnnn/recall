"""A check comes before its verdict (the 500-turn chat, 2026-12-03).

"ok so u = ln x, dv = x^2 dx ... = (x^3 ln x)/3 - x^3/6 + C. is this right?" opened "That's
correct — every piece is right" and found the x^3/6 slip below (aisha#6); "is this right:
integral of 1/(x^2 - 1) dx = (1/2) ln|(x-1)/(x+1)| + C" opened "Not quite" and ended "your
answer is correct" (aisha#134); "check my work: sin x = 1/2 on 0 to 2pi, i got x = pi/6 and
7pi/6" ended on a card reading "7π/6 is the one that slipped" (leo#41).
"""

from __future__ import annotations

from app.modules.chat.prompt_constants.conversation import (
    CHECK_BEFORE_VERDICT,
    FOLLOW_NOTES,
)
from app.modules.chat.prompt_constants.worked import CHECKED_ANSWER_RECORDS, WORKED_BLOCK_CONTRACT


def test_an_answer_to_check_is_checked_before_its_verdict() -> None:
    assert FOLLOW_NOTES["answer"].endswith(CHECK_BEFORE_VERDICT)


def test_a_doubted_claim_is_checked_before_the_reply_opens() -> None:
    # "wait would np.array(x*2) actually give 5.0 tho?" (aisha#58), "so is it 2 Hz or 4 Hz"
    # (aisha#151): both opened on the old claim and corrected it below. The rule sits in the
    # note beside every message after a reply, whatever the read labels the doubt (review of
    # #2756), and the "explain" note no longer asks the old point said again first.
    # (Its words sit in OWN_MISTAKE_HINT; the prompt-copy ratchet pins no more words.)
    assert "CHECK_BEFORE_CLAIM" not in FOLLOW_NOTES["explain"]


def test_a_checked_answer_card_holds_the_right_result_never_a_sentence() -> None:
    assert CHECKED_ANSWER_RECORDS in WORKED_BLOCK_CONTRACT
