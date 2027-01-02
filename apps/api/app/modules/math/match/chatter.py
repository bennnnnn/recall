"""A maths question after a few words of chat: "ok cool. what is 2+2".

The readers take the whole message, so the chat before a question kept it from the
solver: "lol got the second one wrong. random but whats 72 fahrenheit in celsius" and
"random question but what is 2+2" went to the model unchecked. Sentences before it that
hold no given are chat, so the question is the last sentence, without "random but",
"btw" or "ok cool". A digit before it may be a given ("x = 3. What is 2x + 1?"), and so is
a sentence naming a die, coin, deck or bag ("An eight-sided die is rolled."): a reader of
the question alone would assume the fair one, so then nothing is dropped.
"""

from __future__ import annotations

import re

from app.services.text.text_normalize import SENTENCE_BREAK

_CHAT_LEAD = re.compile(
    r"^(?:(?:lol|lmao|haha|ha|ok(?:ay)?|cool|nice|so|and|also|anyway|btw|by\s+the\s+way|hey|"
    r"hmm|oh|wait|alright|random(?:\s+question)?|quick\s+question|unrelated|"
    r"different\s+question|one\s+more|another\s+one)\b\s*[,:!.]?\s*(?:but\s+)?)+",
    re.IGNORECASE,
)

# The chance devices the probability readers assume when the question names none: a fair
# six-sided die, a fair coin, a standard deck, a bag of balls, a spinner. A sentence that
# names one sets the question up ("An eight-sided die is rolled.", "A biased coin is
# tossed."), so it is never dropped as chat; "The homework is due Friday." still is.
_CHANCE_SETUP = re.compile(
    r"\b(?:dice|die|coins?|cards?|decks?|bags?|box(?:es)?|urns?|jars?|balls?|marbles?"
    r"|spinners?)\b",
    re.IGNORECASE,
)


# A change of subject may open an otherwise complete exercise. Only a
# self-contained transition counts, never arbitrary setup or an earlier task.
_TRANSITION = re.compile(
    r"^(?:(?:let['\u2019]s|please)\s+)?(?:switch|change|switching|changing)\s+"
    r"(?:the\s+)?(?:subjects?|topics?)\s*[.:,!?]\s+",
    re.I,
)


def without_chat_opener(text: str) -> str:
    """Remove only conversational framing. Never drop a whole unknown sentence."""
    return _TRANSITION.sub("", _CHAT_LEAD.sub("", text)).strip()


def question_after_chat(text: str) -> str | None:
    """The question after the chat before it, or None when nothing was chat."""
    cleaned = " ".join(text.split())
    sentences = [part for part in SENTENCE_BREAK.split(cleaned) if part]
    if not sentences:
        return None
    *before, last = sentences
    if any(char.isdigit() for sentence in before for char in sentence):
        return None
    if any(_CHANCE_SETUP.search(sentence) for sentence in before):
        return None
    question = without_chat_opener(last)
    if not question or question == cleaned:
        return None
    return question
