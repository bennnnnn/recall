"""The read's follow kinds (``decider_read``'s ``follow``) that several turn paths group alike."""

from __future__ import annotations

# A line that asks the last answer talked through, never worked again.
TALKED_THROUGH = frozenset({"explain", "more"})
# A line that answers the last reply's question or card: the student's answer, never a problem.
ANSWERS_IT = frozenset({"answer", "pick"})
# A line that brings nothing new: its notes give no new information (``FOLLOW_NOTES``).
SAYS_NOTHING_NEW = frozenset({"react", "decline"})
