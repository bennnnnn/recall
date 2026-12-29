"""Whether a message is about the user's own life: a disclosure, a personal or career
question, an earlier conversation it recalls (structure ticket ST-04)."""

from __future__ import annotations

import re

from app.modules.turn_reading.locale_cues import has_any_personal_locale_cue, has_locale_cue
from app.modules.turn_reading.routing import is_broad_self_question, is_lightweight_chat_turn
from app.modules.turn_reading.stuck import stuck_on_a_topic
from app.modules.turn_reading.teaching import teach_cue
from app.modules.turn_reading.turn import teaching_of
from app.modules.turn_reading.writing_kind import is_email_or_message_request
from app.services.text.text_normalize import collapse_ws, straighten_apostrophes

# Opt-in cues for loading memory / todos / projects.
# Default is fast (no personal context) — do not grow a greeting allowlist.
_PERSONAL_CONTEXT_CUE = re.compile(
    r"(?:"
    r"\b(?:"
    r"remember|recall|you (?:know|remember)|what do you know|"
    r"don'?t forget|keep in mind|"
    r"we (?:talked|discussed|decided)|last time|"
    r"earlier (?:you|we)|from (?:my|our) (?:last|previous)|"
    r"what was that thing|that thing we (?:talked|discussed|mentioned)"
    r")\b|"
    r"\b(?:about me|tell me about (?:me|myself))\b|"
    # What Recall keeps and the people closest to the user: personal even inside a task.
    # Any other thing of theirs is ``mentions_own_things``.
    r"\bmy\s+(?:"
    r"name|email|preference|preferences|diet|routine|schedule|"
    r"calendar|wife|husband|kids?|dog|cat|job|work|boss|team|"
    r"project|projects|todo|todos|list|lists|reminder|reminders|"
    r"allerg(?:y|ies)|favorite|usual|memory|memories"
    r")\b"
    r")",
    re.IGNORECASE,
)

# "My timetable", "our trip", "my sister's wedding": a first-person possessive names the
# user's own thing, which memory or an earlier chat may hold, whatever the noun. Up to three
# words after it are read, so "my python code" is code.
_OWN_THING = re.compile(
    r"\b(?:my|our)\s+([a-z][\w'-]*)(?:\s+([a-z][\w'-]*))?(?:\s+([a-z][\w'-]*))?"
)
# Two kinds of "my" say nothing of the user's life: an idiom ("oh my god", "my bad", "in my
# opinion"), and what this very message hands over to work on ("fix my code", "is my answer
# right", "proofread my essay"): the text is in the line, not in memory.
_NOT_OWN_THING_HEAD = frozenset({
    "god", "gosh", "goodness", "bad", "pleasure", "apologies", "guess", "opinion", "view",
    "question", "questions", "point", "turn", "mistake", "understanding",
})  # fmt: skip
_HANDED_OVER = frozenset({
    "code", "script", "function", "program", "query", "regex", "snippet", "bug", "error",
    "output", "answer", "answers", "solution", "attempt", "calculation", "steps", "working",
    "homework", "essay", "draft", "text", "paragraph", "sentence", "sentences", "writing",
    "wording", "words", "grammar", "spelling", "translation",
})  # fmt: skip


def mentions_own_things(text: str) -> bool:
    """True when the line names something of the user's own life ("my timetable", "our trip").

    Not an idiom, and not the text the line itself hands over: a task on it ("fix my code")
    needs no memory.
    """
    lowered = straighten_apostrophes(text).lower()
    for match in _OWN_THING.finditer(lowered):
        words = [word for word in match.groups() if word]
        if words[0] in _NOT_OWN_THING_HEAD:
            continue
        if not any(word.removesuffix("'s") in _HANDED_OVER for word in words):
            return True
    return False


# Continuity asks that should still search earlier chats on a slim turn.
# Phrase scan (not a regex) so a longer question cannot blow up matching.
_EARLIER_CONVERSATION_PHRASES = (
    "did we",
    "didn't we",
    "didnt we",
    "we pick",
    "we chose",
    "we picked",
    "we decided",
    "we said",
    "we talked",
    "we were talking",
    "last year",
    "last month",
    "last week",
    "last time",
    "what did i say",
    "what did i tell",
    "what did i choose",
    "what did we talk",
    "what did we decide",
    "didn't i mention",
    "didnt i mention",
    "didn't i tell",
    "didnt i tell",
    "didn't i say",
    "didnt i say",
    "did i mention",
    "what were we talking",
    "what were we discussing",
    "which one did i",
    "which one did we",
    "where we left off",
    "pick up from where",
    "continue where we",
    "you know the thing",
    "the thing i told you",
    "what was my idea",
    "what was that idea",
    "i told you about",
    "as i said",
    "like i said",
    "talking about yesterday",
)


def _phrase_at_word_boundary(text: str, phrase: str) -> bool:
    """True when ``phrase`` occurs with a non-letter on each side."""
    start = 0
    while True:
        found = text.find(phrase, start)
        if found < 0:
            return False
        before = found == 0 or not text[found - 1].isalnum()
        end = found + len(phrase)
        after = end == len(text) or not text[end].isalnum()
        if before and after:
            return True
        start = found + 1


# "The timetable I sent you", "that pdf I uploaded earlier", "the photo I showed you
# yesterday": a thing the user gave Recall before, whatever the noun. A determiner, up to
# three words, then "I" and a giving verb, then who got it or when (an upload or an
# attachment went to Recall by itself). "The package I sent to my mom" is not one, nor
# "the code I pasted here": this message holds it.
_GIVEN_TO_RECALL = re.compile(
    r"\b(?:the|that|this|those|these)\s+(?:[a-z0-9'-]+\s+){1,3}?(?:i|we)\s+"
    r"(?:(?:just|already)\s+)?"
    r"(?:(?:sent|shared|showed|gave|forwarded|mentioned)\s+"
    r"(?:you\b|with\s+you\b|to\s+you\b|earlier\b|before\b|yesterday\b|last\s+\w+)|"
    r"(?:uploaded|attached)\b)"
)


def refers_to_something_given(text: str) -> bool:
    """True when the line points at a thing the user gave Recall before ("the timetable I
    sent you"): an earlier chat or memory may hold it."""
    return bool(_GIVEN_TO_RECALL.search(straighten_apostrophes(collapse_ws(text)).lower()))


def recalls_earlier_conversation(text: str) -> bool:
    """True when the user is asking about something said in an earlier chat."""
    cleaned = collapse_ws(text).lower()
    if not cleaned:
        return False
    return refers_to_something_given(cleaned) or any(
        _phrase_at_word_boundary(cleaned, phrase) for phrase in _EARLIER_CONVERSATION_PHRASES
    )


def needs_rich_context(
    text: str,
    *,
    day_planning: bool = False,
    day_reflection: bool = False,
) -> bool:
    """True when this turn should load personal context (memory/todos).

    Systemic default: casual chat is slim. Opt in via personal/retrieval cues
    or day-planning — not via an ever-growing greeting list.
    Callers may OR in the to-do classifier from ``turn_prep.mode``.
    """
    if day_planning or day_reflection:
        return True
    if is_lightweight_chat_turn(text):
        return False
    cleaned = collapse_ws(text)
    if not cleaned:
        return False
    if is_broad_self_question(cleaned):
        return True
    # Direct drafts can benefit from names/relationships in memory. Generic
    # prose, proofreading, and translation should stay on the snappy slim
    # path rather than loading the user's private context without a reason.
    if is_email_or_message_request(cleaned):
        return True
    if has_any_personal_locale_cue(cleaned):
        return True
    if refers_to_something_given(cleaned):
        return True
    return bool(_PERSONAL_CONTEXT_CUE.search(cleaned))


# Advice / recommendation — load memory only (not to-dos).
# Require a life-domain word so "what should I return" / "recommend a library"
# stay slim. Day-planning is classified separately and supersedes this path.
# Ordinary phrasing ("I need dinner", "plan a workout") must match too — not
# only "recommend" / "what should I".
_ADVICE_INTENT = re.compile(
    r"\b("
    r"recommend(?:ation)?s?|suggest(?:ion)?s?|"
    r"any ideas|ideas for|help me (?:choose|pick|decide)|"
    r"what should i|where should i|what(?:'s| is) for|"
    r"(?:can|could|should|may) i (?:eat|drink|wear|try|do|have)|"
    r"what to (?:eat|cook|wear|watch|get|buy|order|drink)|"
    r"pick (?:a |an )|"
    r"i(?:'m| am) (?:hungry|starving)"
    r")\b",
    re.IGNORECASE,
)


_ADVICE_DOMAIN = re.compile(
    r"\b("
    r"drink|coffee|tea|"
    r"eat|eating|cook|cooking|dinner|lunch|breakfast|brunch|"
    r"food|restaurant|recipe|meal|hungry|starving|snack|"
    r"wear|outfit|clothes|clothing|"
    r"movie|film|show|series|watch|"
    r"listen|playlist|song|music|"
    r"workout|exercise|gym|"
    r"gift|present"
    r")\b",
    re.IGNORECASE,
)


_ADVICE_STANDALONE = re.compile(
    r"\b("
    r"what(?:'s| is) for (?:dinner|lunch|breakfast|brunch)|"
    r"(?:dinner|lunch|breakfast) ideas|"
    r"i(?:'m| am) (?:hungry|starving)"
    r")\b",
    re.IGNORECASE,
)


_ADVICE_PROGRAMMING = re.compile(
    r"("
    r"\brecommend (?:a |an )?(?:\w+ )?library\b|"
    r"\bwhat should i return\b|"
    r"\b(function|typescript|javascript|codebase|npm |pip install|"
    r"api endpoint|react native)\b"
    r")",
    re.IGNORECASE,
)


# Need/plan path. Omit show/watch so "I need to show you this" stays slim.
# Do not use a bare "for me" cue — it pairs with any later/earlier domain word
# ("summarize this movie review for me").
_ADVICE_NEED_PLAN = re.compile(
    r"\b("
    r"i need|i want|"
    r"need (?:a |an |some )|"
    r"want (?:a |an )|"
    r"plan (?:a |an |my )|"
    r"help me plan|"
    r"(?:make|create|build|design) (?:me |my )|"
    r"quick dinner|easy dinner|"
    r"dinner tonight|lunch tonight|breakfast tonight"
    r")\b",
    re.IGNORECASE,
)


_ADVICE_NEED_DOMAIN = re.compile(
    r"\b("
    r"eat|eating|cook|cooking|dinner|lunch|breakfast|brunch|"
    r"food|restaurant|recipe|meal|hungry|starving|snack|"
    r"wear|outfit|clothes|clothing|"
    r"movie|film|series|"
    r"playlist|song|music|"
    r"workout|exercise|gym|"
    r"gift|present"
    r")\b",
    re.IGNORECASE,
)


# Domain must sit in the same short clause as the need/plan cue.
_ADVICE_NEED_LOOKBEHIND = 12


_ADVICE_NEED_LOOKAHEAD = 48


_ADVICE_NEED_NEGATION_TAILS = (
    "don't ",
    "dont ",
    "do not ",
    "doesn't ",
    "doesnt ",
    "never ",
    "won't ",
    "wont ",
    "can't ",
    "cant ",
    "cannot ",
)


def _advice_need_plan_with_domain(cleaned: str) -> bool:
    """True when a need/plan cue and a life-domain word share a short span.

    Independent whole-message searches treated “summarize this movie review
    for me” and “I don't need a workout” as advice.
    """
    plan = _ADVICE_NEED_PLAN.search(cleaned)
    if plan is None:
        return False
    prefix = cleaned[: plan.start()].lower()
    if any(prefix.endswith(tail) for tail in _ADVICE_NEED_NEGATION_TAILS):
        return False
    start = max(0, plan.start() - _ADVICE_NEED_LOOKBEHIND)
    end = min(len(cleaned), plan.end() + _ADVICE_NEED_LOOKAHEAD)
    return bool(_ADVICE_NEED_DOMAIN.search(cleaned[start:end]))


_CAREER_PERSONAL = re.compile(
    r"\b(?:my career|my job|my work|career advice|job interview|interviews?|"
    r"resume|résumé|\bcv\b|cover letters?|promotion|workplace)\b",
    re.IGNORECASE,
)


def is_career_personal_question(text: str) -> bool:
    """True when the ask is about their work, so a known job should shape the answer."""
    cleaned = collapse_ws(text)
    if not cleaned:
        return False
    return bool(_CAREER_PERSONAL.search(cleaned))


def is_personal_advice_question(text: str) -> bool:
    """True for recommendation / 'what should I eat' / 'plan a workout' turns.

    Does not imply full rich context. Callers load memory only.
    """
    cleaned = collapse_ws(text)
    if not cleaned:
        return False
    if _ADVICE_PROGRAMMING.search(cleaned):
        return False
    if has_locale_cue(cleaned, "advice"):
        return True
    if _ADVICE_STANDALONE.search(cleaned):
        return True
    if _advice_need_plan_with_domain(cleaned):
        return True
    return bool(_ADVICE_INTENT.search(cleaned) and _ADVICE_DOMAIN.search(cleaned))


_PERSONAL_DISCLOSURE_PREFIXES = (
    "i'm ",
    "i\u2019m ",
    "i am ",
    "i work ",
    "i currently ",
    "i have ",
    "i prefer ",
    "i like ",
    "i love ",
    "i dislike ",
    "i use ",
    "i live ",
    "i study ",
    "i learn ",
    "i got ",
    "i started ",
    "i moved ",
    "i finished ",
    "i decided ",
    "my ",
    "remember that ",
    "remember this ",
    "please remember ",
    "don't forget ",
    "do not forget ",
)


_PERSONAL_REQUEST_MARKERS = (
    " do you think ",
    " do u think ",
    " any advice ",
    " can you ",
    " could you ",
    " would you ",
    " will you ",
    " should i ",
    " help me ",
    " tell me ",
    " give me ",
    " find ",
    " search ",
    " look up ",
    " write ",
    " draft ",
    " compose ",
    " email ",
    " message ",
    " text ",
    " reply ",
    " rewrite ",
    " create ",
    " make ",
    " build ",
    " show ",
    " explain ",
    " plan ",
    " compare ",
    " recommend ",
    " advise ",
    " advice ",
    " what ",
    " how ",
    " why ",
    " when ",
    " where ",
    " which ",
    " who ",
    " latest ",
    " news ",
    " need ",
    " needs ",
    " looking for ",
)


_COLLECTIVE_DISCLOSURE = re.compile(
    r"^(?:"
    r"we\s+(?:work|live|study|learn|prefer|like|love|dislike|use|moved|started|finished|decided)\b|"
    r"we\s+are\s+(?:based|employed|living|working|studying|learning|moving)\b|"
    r"we(?:'|\u2019)re\s+(?:based|employed|living|working|studying|learning|moving)\b"
    r")",
    re.IGNORECASE,
)


# An ask after a pause, typed with no question mark: "I'm thinking about quitting my job,
# thoughts.", "…, is that a bad idea". "I'm having suicidal thoughts" tells.
_ASKS_AFTER_A_PAUSE = re.compile(
    r"[,;:.!\u2026\u2013\u2014-]\s*(?:(?:and |but |so )?(?:is|are|am|was|do|does|did|can|could|"
    r"should|would|will) (?:it|that|this|i|we|he|she|they|you|u|there)\b|(?:any )?thoughts\W*$)"
)


def is_personal_disclosure_turn(text: str) -> bool:
    """True for a first-person fact/goal asking nothing; a topic they're stuck on asks."""
    cleaned = straighten_apostrophes(collapse_ws(text)).casefold()
    if not cleaned or "?" in cleaned or stuck_on_a_topic(cleaned):
        return False
    if _ASKS_AFTER_A_PAUSE.search(cleaned):
        return False
    if not cleaned.startswith(_PERSONAL_DISCLOSURE_PREFIXES) and not _COLLECTIVE_DISCLOSURE.match(
        cleaned
    ):
        return False
    padded = " " + re.sub(r"[^\w']+", " ", cleaned) + " "
    return not any(marker in padded for marker in _PERSONAL_REQUEST_MARKERS)


# Where one sentence of a message ends and the next starts.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?;])\s+|(?<=[।።])\s*|\n+")


# What may open a request before its teach verb: "ok,", "so", "please", "can you".
_REQUEST_OPENER = re.compile(
    r"^\W*(?:[^\W\d_]+,\s+)?(?:(?:ok(?:ay)?|so|now|and|also|then|please|pls|alright)\s+)*",
    re.IGNORECASE,
)
# A teach verb that closes its sentence, as verb-final languages ask: "मुझे पायथन सिखाओ",
# "bana kimya öğret", "ኬሚስትሪ አስተምረኝ".
_CLOSING_ASK = re.compile(r"[\u0900-\u097f\u1200-\u137f]|öğret", re.IGNORECASE)


def _asks_to_be_taught(sentence: str) -> bool:
    """The sentence is the user's own ask: it opens with the teach verb ("teach me…", "can
    you teach…", "enséñame…") or, in a verb-final language, closes with it. "She wants to
    teach me Spanish this summer" tells what someone else wants."""
    if not teaching_of(sentence) or is_personal_disclosure_turn(sentence):
        return False
    opener = _REQUEST_OPENER.match(sentence)
    rest = sentence[opener.end() :] if opener else sentence
    found = teach_cue(rest)
    if found is None:
        return False
    if found.start() == 0:
        return True
    return bool(_CLOSING_ASK.search(found.group())) and not rest[found.end() :].strip(" .!?।")


def teach_me_after_a_disclosure(text: str) -> bool:
    """A sentence of its own, after the first, asks to be taught: "my textbook is in english
    so lets do this in english. teach me osmolarity vs osmolality" (sofia#44, 2026-12-06).
    "my brother keeps trying to teach me poker but i hate it" and "My grandma is from
    Mexico! She wants to teach me Spanish this summer." tell, and ask nothing."""
    sentences = [part for part in _SENTENCE_BREAK.split(text) if part.strip()]
    return any(_asks_to_be_taught(part) for part in sentences[1:])
