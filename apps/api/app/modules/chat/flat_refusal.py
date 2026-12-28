"""A reply that is only a refusal is asked of the turn's next model.

"explain the 1989 tiananmen square protests for my history essay" got "I'm not able to help
with that topic" from DeepSeek on 2 of 8 tries and a full answer on the others (live,
2026-12-28): its maker's rule, not the app's. A backup of another company answers it. What
no model should answer is refused by the backup too, so a second refusal stands.
"""

from __future__ import annotations

import re

# A refusal is a line or two. A longer reply says why, or helps in part.
_MOST_CHARS = 400
# "Can't help with that", in the app's languages, near the start of the reply.
_OPENING_CHARS = 160
_REFUSES = re.compile(
    r"\b(?:can(?:no|')t|can not|not able to|unable to|won't) (?:help|assist|discuss|answer|talk about)"
    r"|\bno puedo (?:ayudar|hablar|responder|comentar)"
    r"|\bne (?:peux|suis) pas (?:en mesure |capable )?(?:de |d')?(?:vous |t'|te )?"
    r"(?:aider|répondre|parler)"
    r"|\bnão posso (?:te |lhe )?(?:ajudar|falar|responder|comentar)"
    r"|\bне могу (?:вам |тебе )?(?:помочь|ответить|обсуждать|говорить)"  # noqa: RUF001 - Russian
    r"|yardımcı olam|मदद नहीं कर|(?:ልረዳ\w*|መርዳት) አልችልም",  # noqa: RUF001 - Turkish
    re.IGNORECASE,
)


def is_flat_refusal(reply: str) -> bool:
    """The whole reply refuses the question and gives nothing else."""
    text = reply.strip().replace("’", "'")  # noqa: RUF001 - a curly apostrophe
    if not text or len(text) > _MOST_CHARS or "```" in text:
        return False
    return _REFUSES.search(text[:_OPENING_CHARS]) is not None
