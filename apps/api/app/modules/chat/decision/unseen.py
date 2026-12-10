"""What a turn's read could not see, and what it changes in the read.

The read takes the line's words alone: never the photo or the file sent with it, nor the
problem in a scan.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.modules.chat.decision.follow_kinds import SAYS_NOTHING_NEW

if TYPE_CHECKING:
    from app.modules.chat.decision.turn_decision import TurnDecision


def as_sent(
    decided: TurnDecision | None, *, problem_unseen: bool, attached: bool
) -> TurnDecision | None:
    """``decided`` for the message as it was sent.

    ``attached``: a line sent with a photo or a file is never a bare reaction or a no, since
    the file is something new. "ugh these two r killing me" over a worksheet read as a
    reaction, and the reply only sympathised (QA chat, 2026-12-09).

    ``problem_unseen``: a scan sent as the scanner's caption alone. The read saw the app's
    words, not the problem in the photo, and called every one hard, so the reply thought for
    20 s first (QA walk, 2026-12-02). Its effort is no reading of the problem; the rest of it
    stands.
    """
    if decided is None:
        return None
    if attached and decided.follow in SAYS_NOTHING_NEW:
        decided = decided.model_copy(update={"follow": "none"})
    if problem_unseen:
        decided = decided.model_copy(
            update={"effort": "none", "think": False, "hard": False, "hard_odds": None}
        )
    return decided
