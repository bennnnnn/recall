"""What a message says about the turn it starts: a confirmation, a reply to an offer, a
light turn (structure ticket ST-04). Personal turns are ``personal``'s."""

from __future__ import annotations

import re

from app.modules.turn_reading.lesson_flow import lesson_step
from app.services.text.md_fence_scan import without_fences
from app.services.text.text_normalize import collapse_ws, straighten_apostrophes
from app.services.time import time_context as time_context_service

# Patterns assume input was passed through ``collapse_ws`` (single spaces only).
# A question about the user as a whole, read as a small grammar rather than a phrase list:
# what Recall knows, remembers or has saved (the verb) about me or myself (the object, and
# nothing after it but "so far"). "What do you remember about my trip" names something
# else and stays a question about that.
_KNOWS = (
    r"(?: (?:do|did|can|could|would) (?:you|u) (?:\w+ )?(?:know|remember|recall)"
    r"| (?:have|has) (?:you|u) (?:\w+ )?(?:saved|stored|learned|learnt|remembered|noted|kept"
    r"|gathered|collected|got|picked up|figured out)"
    r"| do (?:you|u) have(?: saved| stored| on file| in memory)?"
    r"|(?: is| are|'s) (?:saved|stored|on file|in (?:your )?memory)"
    r"| (?:you|u)(?:'ve| have)? (?:know|remember|recall|have(?: saved| stored)?|saved|stored"
    r"|learned|learnt|got))"
)
_ME = r"(?:me|myself)"
_BROAD_SELF_QUESTION = re.compile(
    r"^(?:(?:so|ok|okay|hey|and|now|then|honestly)[,!]? )?(?:"
    r"who am i|what am i(?: like)?|what(?:'re| are) i like"
    rf"|describe {_ME}|tell me (?:all |everything )?about {_ME}"
    r"|(?:(?:tell|show) me |list )?(?:what|how much|everything|all|anything)"
    r"(?: else| all| exactly| (?:info|information|details|facts|memories|data|notes))?(?: that)?"
    rf"{_KNOWS} (?:about|abt|of|on) {_ME}"
    rf"|(?:do|did) (?:you|u) (?:\w+ )?(?:know|remember) (?:anything (?:about|abt|of) )?{_ME}"
    r")(?: so far| already| yet| now| at all)?[.!?]*$",
    re.IGNORECASE,
)


def is_broad_self_question(text: str) -> bool:
    """A question about the user as a whole ("who am I", "what do you remember about me").

    Such a turn reads all of their saved facts, not the few nearest the question: the
    question names nothing a search could find.
    """
    cleaned = straighten_apostrophes(collapse_ws(text))
    if not cleaned or time_context_service.is_location_question(cleaned):
        return False
    return bool(_BROAD_SELF_QUESTION.match(cleaned))


# Social turns stand alone; replies answer whatever the assistant just said.
# The words themselves, one owner: memory skips a line that is only one of them.
SOCIAL_WORDS = (
    *("hi", "hello", "hey", "hiya", "yo", "sup"),
    *("thanks", "thank you", "thx", "ty"),
    *("bye", "goodbye", "cya", "see ya"),
    *("lol", "lmao", "haha", "hehe"),
)
REPLY_WORDS = (
    *("ok", "okay", "k", "cool", "nice", "great", "perfect", "awesome"),
    *("got it", "sounds good", "makes sense", "understood"),
    *("yes", "no", "go", "yep", "nope", "sure"),
)
_SOCIAL_WORDS = "|".join(SOCIAL_WORDS)


_REPLY_WORDS = "|".join(REPLY_WORDS)


_THANKS_TAIL = r"(?:[!?.…, ]+(?:thanks|thank you|thx))?[!?.… ]*$"


_LIGHTWEIGHT_TURN = re.compile(
    rf"^(?:{_SOCIAL_WORDS}|{_REPLY_WORDS}){_THANKS_TAIL}",
    re.IGNORECASE,
)


_SHORT_REPLY = re.compile(rf"^(?:{_REPLY_WORDS}){_THANKS_TAIL}", re.IGNORECASE)


# Accepting an offer — not a greeting. "no" / "thanks" / "hi" stay off this list.
_SHORT_CONFIRMATION = re.compile(
    r"^(?:"
    r"yes|yep|yeah|yup|yea|"
    r"sure(?: thing)?|"
    r"ok(?:ay)?|k|"
    r"go(?: ahead)?|"
    r"do it|please|proceed|"
    r"yes please|ok go"
    r")[!?.… ]*$",
    re.IGNORECASE,
)


# Phrase scan on the prior assistant tail (no regex over the body).
_OFFER_PHRASES = (
    "want me to",
    "shall i",
    "should i",
    "i can check",
    "i can look",
    "i can search",
    "i can draft",
    "i can write",
    "i can make",
    "i can draw",
    "i can show",
    "i can send",
    "i can find",
    "i can help",
    "i can do that",
    "i could",
    "happy to",
    "let me know",
    "if you'd like",
    "if you would like",
    "if you want",
)


def is_short_confirmation(text: str) -> bool:
    """True for yes / go / sure — not hi, thanks, or no."""
    cleaned = collapse_ws(text)
    if not cleaned:
        return False
    return bool(_SHORT_CONFIRMATION.match(cleaned))


def is_short_reply(text: str) -> bool:
    """True for yes / no / got it / understood — an answer to the last assistant turn.

    Unlike hi / thanks / bye, its meaning depends on what the assistant just
    said, so the turn needs the recent window ("Understood?" → "no").
    """
    cleaned = collapse_ws(text)
    if not cleaned:
        return False
    if is_short_confirmation(cleaned):
        return True
    return len(cleaned) <= 24 and bool(_SHORT_REPLY.match(cleaned))


def prior_looks_like_offer(prior_assistant: str | None) -> bool:
    """True when the last assistant turn offered to do something or asked a question, in
    its prose: a searched reply ending "Do you want more detail on any of these?" is saved
    with its ```sources list after it, and "Yes" to it was read as small talk and answered
    with a question (2026-11-11)."""
    if not prior_assistant:
        return False
    # A lesson step ends on a check question, even when its options trail it or a card
    # holds them.
    if lesson_step(prior_assistant) is not None:
        return True
    cleaned = collapse_ws(without_fences(prior_assistant))
    if not cleaned:
        return False
    tail = cleaned[-400:].lower()
    if any(phrase in tail for phrase in _OFFER_PHRASES):
        return True
    return "?" in cleaned[-200:]


# Emoji, flags, joiners ("hi 👋" is "hi"); of U+2300-23FF only the watch, hourglasses, keyboard
# and media buttons (⏳ stayed in homework), never maths brackets. Escapes, not characters.
EMOJI = re.compile(
    r"[\U0001f1e6-\U0001f1ff\U0001f300-\U0001faff\u2600-\u27bf\u2b00-\u2bff\ufe0f\u200d"
    r"\u231a\u231b\u2328\u23cf\u23e9-\u23f3\u23f8-\u23fa"
    # The geometric shapes drawn as emoji (▪ ▫ ▶ ◀ ◻ ◼ ◽ ◾): "◻️ **Right**" lost only its
    # variation mark and kept a box (the owner's chat, 2026-12-12). Never △ or ■, which are
    # a triangle's name and a text bullet.
    r"\u25aa\u25ab\u25b6\u25c0\u25fb-\u25fe]+"
)


def is_lightweight_chat_turn(
    text: str,
    *,
    prior_assistant: str | None = None,
) -> bool:
    """Ultra-brief social turns (hi / thanks / ok) — short reply style only.

    Memory / status theater is gated separately by ``needs_rich_context`` so we
    do not grow this allowlist for every casual phrase ("how is ur day", etc.).
    A short yes / no / got it after a question or an offer is an answer
    (follow-through, or "no" to "Understood?"), not a greeting.
    """
    cleaned = collapse_ws(text)
    if not cleaned:
        return True
    # "👍" alone is an acknowledgement; "hi 👋" is "hi".
    cleaned = collapse_ws(EMOJI.sub(" ", cleaned))
    if not cleaned:
        return True
    # Only real greetings (hi, ok, go). A short fragment stays with the
    # thread so the solver can keep the open problem.
    looks_light = len(cleaned) <= 24 and bool(_LIGHTWEIGHT_TURN.match(cleaned))
    if not looks_light:
        return False
    if is_short_reply(cleaned) and prior_looks_like_offer(prior_assistant):
        return False
    return True
