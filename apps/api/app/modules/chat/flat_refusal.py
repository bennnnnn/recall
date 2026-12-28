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
_THING = r"(?: [^\W\d_]+)?"  # "that topic", "este tema"
# "I can't help with that", as a whole sentence, in the app's languages. A reason or help in
# the same sentence ("I can't answer that without the loan amount", "I can't help but laugh")
# is no refusal.
_REFUSES = re.compile(
    r"(?:[^,،፣]{1,30}[,፣] ?)?(?:"
    r"(?:but )?i(?:(?: can(?:no|')t| can not| won't)|(?:'m| am) (?:not able|unable) to)"
    r" (?:help|assist|answer|discuss|talk about)(?: you)?(?: with)? (?:that|this)" + _THING + r"|"
    r"(?:pero )?no puedo (?:ayudar(?:te|le)?|hablar|responder|comentar)(?: (?:a|de|con|sobre|en))?"
    r" es[aeot]\w*" + _THING + r"|"
    r"(?:mais )?je ne (?:peux pas|suis pas (?:en mesure|capable) de) (?:vous |t'|te )?"
    r"(?:aider|répondre|parler)(?: (?:à|de|sur|avec))? (?:ce|cet|cette|cela|ça)" + _THING + r"|"
    r"(?:mas )?não posso (?:te |lhe )?(?:ajudar|falar|responder|comentar)(?:-lo)?"
    r"(?: (?:a|com|sobre|de))? (?:n|d)?(?:iss?t?o|ess[ae]|est[ae])" + _THING + r"|"
    r"(?:но )?я не могу (?:вам |тебе )?(?:помочь|ответить|обсуждать|говорить)"
    r"(?: (?:с|на|об?|в))? эт\w+" + _THING + r"|"  # noqa: RUF001 - Russian
    r"bu [^.,]{1,20} (?:yardımcı olam\w+|(?:yanıt|cevap) veremem)|"  # noqa: RUF001 - Turkish
    r"[^.,]{0,15}\bइस [^.,]{1,20} मदद नहीं कर सकत\S*(?: हूँ| हूं)?|"
    r"በዚህ \S+ (?:ልረዳ\S*|መርዳት) አልችልም"
    r")",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"[^.!?।።\n]+[.!?।።]*")
# The refusal is said first, or right after "I'm sorry."
_FIRST_SENTENCES = 2


def is_flat_refusal(reply: str) -> bool:
    """The whole reply refuses the question and gives nothing else. One that asks them
    something is helping."""
    text = reply.strip().replace("’", "'")  # noqa: RUF001 - a curly apostrophe
    if not text or len(text) > _MOST_CHARS or "```" in text or "?" in text:
        return False
    first = [each.strip(" .!।።") for each in _SENTENCE.findall(text)[:_FIRST_SENTENCES]]
    return any(_REFUSES.fullmatch(each) for each in first)
