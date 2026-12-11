"""The read's follow kinds (``decider_read``'s ``follow``) that several turn paths group alike."""

from __future__ import annotations

from typing import Any

# A line that goes on with what the chat was about: it answers, asks more of it or changes
# it, never a new question, a thanks or a no.
GOES_ON = frozenset({"solve", "explain", "more", "change", "draw", "accept", "pick", "answer"})

# A line that asks the last answer talked through, never worked again.
TALKED_THROUGH = frozenset({"explain", "more"})
# A line that answers the last reply's question or card: the student's answer, never a problem.
ANSWERS_IT = frozenset({"answer", "pick"})
# A line that brings nothing new: its notes give no new information (``FOLLOW_NOTES``).
SAYS_NOTHING_NEW = frozenset({"react", "decline"})


def stands_alone(ctx: Any) -> bool:
    """The turn's read says the message stands alone: a new question or request, not one on
    the last reply (``follow`` "none")."""
    from app.core.aio import settled_result

    live = getattr(ctx, "live_read", None)
    read = settled_result(live) if live is not None else None
    return read is not None and read.follow == "none"
