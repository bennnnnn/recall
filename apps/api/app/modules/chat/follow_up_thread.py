"""Which subject problem a line follows up on.

"Why do we divide distance by time?" names no subject itself; it belongs to the bike
problem a line or two back. Any question within three user lines continues the problem,
with one exception. Live (2026-10-25), "cool. i'm going to lisbon next month for 4 days,
what should i not miss?" two lines after a rectangle problem got "What if perimeter was
48 cm?" under its travel tips. A line that names a topic of its own (three topic words or
more) and points nowhere back ("same", "what if", "why?", "again", "more simply"; "it" or
"that" only in a line with no topic of its own) must have a reply that still works the
problem (``follow_up_ground``). A follow-up
the chat showed and the user tapped, a line that points back and a short line continue it,
as before: a missed new topic shows odd questions, a lost follow-up shows none. A read of
the user's To-do list follows up on nothing (``related_questions``).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.core.readings import read_aside
from app.modules.chat.continuation_subject import is_new_problem_request, is_pure_continuation
from app.modules.chat.follow_up_ground import works_the_problem
from app.modules.chat.follow_up_words import topic_words
from app.modules.turn_reading.routing import is_lightweight_chat_turn
from app.services.stem.problem_followup import message_role_content
from app.services.subjects.dispatch import detect_subject
from app.services.text.text_normalize import collapse_ws, straighten_apostrophes

# A follow-up ("why?") belongs to a problem a few user lines back; further is stale.
_THREAD_USER_TURNS = 3
_FOLLOW_UP_LEADS = frozenset(
    {
        "why",
        "how",
        "what",
        "when",
        "where",
        "which",
        "can",
        "could",
        "is",
        "are",
        "does",
        "do",
        "explain",
        "show",
        "give",
        "try",
        "solve",
        "find",
        "and",
        "but",
        "so",
        "if",
    }
)
# A line that points back at the problem: "what if", "why?", "what if i used a ramp
# instead?", "can you explain it more simply?". A question about the reasoning does too:
# "why must temperatures be in kelvin for gas laws?", "how come it's squared?", "what does
# the negative sign tell us?".
_POINTS_BACK = re.compile(
    r"^(?:what|and) if\b|^(?:why|how come)\b|"
    r"^what (?:does|do)\b.*\b(?:mean|tell|show|represent|stand for)\b|"
    r"\b(?:same|instead|again|another|simpler|simply)\b",
    re.IGNORECASE,
)
# A pronoun points back too, in a line with no topic of its own: "is that fast for a car?".
# In a line that names one it points inside the line: live (2026-11-02), "Maya texted back:
# ok see you at lunch :) Is that a good sign?" two lines after an acceleration problem got
# "What if the time was 4 s?" under its reply about Maya. "This week" and "that night"
# point at a time, not at the problem.
_PRONOUN = re.compile(
    r"\b(?:it|its|they|them|their)\b|"
    r"\b(?:this|that|these|those)\b(?!\s+(?:week|weekend|morning|afternoon|evening|night|"
    r"year|month|summer|winter|spring|fall)\b)",
    re.IGNORECASE,
)
# Three topic words name a topic of their own; "why the product rule?" names a part of it.
_OWN_TOPIC_WORDS = 3
# English function words. The topic-word rules are English: "¿por qué restamos tres en los
# dos lados?" holds four words that are no topic, and a reply in Spanish shares no English
# word with the problem. A line without one keeps the rule that came before: it continues.
_ENGLISH = re.compile(
    r"\b(?:the|and|of|to|you|your|my|it|what|why|how|when|where|which|who|does|did|can|"
    r"could|would|should|this|that|with|for|are|is)\b",
    re.IGNORECASE,
)


def subject_for_related(text: str) -> str | None:
    """Math, physics or chemistry: the subject that solves it. Anything else is skipped."""
    cleaned = collapse_ws(text)
    return detect_subject(cleaned) if cleaned else None


def _continues_thread(text: str) -> bool:
    """A question or a "one more" about the open problem, not small talk."""
    cleaned = collapse_ws(text)
    if not cleaned or is_lightweight_chat_turn(cleaned):
        return False
    if is_pure_continuation(cleaned) or is_new_problem_request(cleaned):
        return True
    words = cleaned.casefold().split()
    return cleaned.endswith("?") or (bool(words) and words[0].strip(",.") in _FOLLOW_UP_LEADS)


@dataclass(frozen=True)
class Followed:
    """What the turn's reads say a line follows (``chat.follow_up_read``): the problem the
    follow-up read named, or None when the turn's read says the line stands alone."""

    problem: str | None = None


def thread_problem(
    question: str,
    prior: Sequence[Any] | None,
    answer: str | None = None,
    shown: Sequence[str] | None = (),
    followed: Followed | None = None,
) -> str | None:
    """The subject problem this line follows up on, or None.

    "Why do we divide distance by time?" names no subject itself, so the
    follow-ups would stop after the first tapped "why". It still belongs to
    the bike problem two lines back. ``followed``, the turn's reads, decides
    when it has an answer: the problem the line follows, or none for a line that
    stands alone ("Explain the advantage of scientific notation" after a coins
    problem kept the coins' questions, 2026-11-18). Without it, given the turn's
    ``answer`` and the follow-ups the chat ``shown`` (None while they are not
    known), a line on a topic of its own needs a reply that still works the
    problem: travel tips under a Lisbon question do not, nor does a line after them.
    """
    if subject_for_related(question) is not None:
        return question
    if followed is not None:
        named = followed.problem
        return named if named is not None and subject_for_related(named) is not None else None
    if not prior or not _continues_thread(question):
        return None
    since: list[tuple[str, str]] = []
    users = 0
    for message in reversed(prior):
        role, content = message_role_content(message)
        if role not in ("user", "assistant") or not content or not content.strip():
            continue
        if role == "user":
            users += 1
            if users > _THREAD_USER_TURNS:
                return None
            if subject_for_related(content) is not None:
                turn = (question, answer)
                return content if _still_on(content, since[::-1], turn, shown) else None
        since.append((role, content))
    return None


# The longest the reply's end waits for the lines' subjects; past it they are read when asked.
_READ_SECONDS = 1.0


async def read_thread_subjects(
    question: str, prior: Sequence[Any] | None, followed: Followed | None
) -> None:
    """The subject of every line ``thread_problem`` may ask about, read in the SymPy pool and
    kept for the turn, so choosing the follow-up questions reads none on the event loop
    (golden rule 7). The turn read its own message; a problem the read named, or an earlier
    line, it did not: "can u explain what the electron transport chain does" read the subject
    of the problem before it on the loop as the reply finished (live chat, 2026-12-09)."""
    await read_aside(
        _read_subjects, _thread_texts(question, prior, followed), timeout=_READ_SECONDS
    )


def _thread_texts(
    question: str, prior: Sequence[Any] | None, followed: Followed | None
) -> list[str]:
    """The lines ``thread_problem`` may read the subject of: the message, then the problem the
    read named, or else the user's lines it looks back over."""
    texts = [question]
    if followed is not None:
        return texts if followed.problem is None else [*texts, followed.problem]
    users = 0
    for message in reversed(prior or []):
        role, content = message_role_content(message)
        if role != "user" or not content or not content.strip():
            continue
        users += 1
        if users > _THREAD_USER_TURNS:
            break
        texts.append(content)
    return texts


def _read_subjects(texts: Sequence[str]) -> None:
    """Each line's subject, read where this runs (the pool) and so kept."""
    for text in texts:
        subject_for_related(text)


def _still_on(
    problem: str,
    since: list[tuple[str, str]],
    turn: tuple[str, str | None],
    shown: Sequence[str] | None,
) -> bool:
    """Whether this turn still works ``problem``. ``since`` is the chat after it, oldest
    first. A tapped follow-up and a line that points back continue it. Otherwise, once a
    question in between names its own topic and its reply leaves the problem, the turn's
    own reply must work it, however short the line ("what about the food there?" after
    Lisbon tips). A remark in between ("she says thanks!") asks nothing and leaves
    nothing."""
    question, answer = turn
    if answer is None or shown is None or _follows_on(question, shown):
        return True
    reply = since[0][1] if since and since[0][0] == "assistant" else None
    left = any(
        _continues_thread(line)
        and _names_its_own_topic(line, shown)
        and not works_the_problem(problem, reply, line, said)
        for line, said in _turns(since[1:] if reply is not None else since)
    )
    if left or _names_its_own_topic(question, shown):
        return works_the_problem(problem, reply, question, answer)
    return True


def _turns(messages: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Each user line with the reply after it."""
    turns: list[tuple[str, str]] = []
    for role, content in messages:
        if role == "user":
            turns.append((content, ""))
        elif turns and not turns[-1][1]:
            turns[-1] = (turns[-1][0], content)
    return turns


def _names_its_own_topic(question: str, shown: Sequence[str]) -> bool:
    """An English line with three topic words or more that does not follow on."""
    line = straighten_apostrophes(collapse_ws(question))
    if _follows_on(line, shown):
        return False
    return _own_topic(line)


def _own_topic(line: str) -> bool:
    """Three topic words or more, in English (the topic-word rules are English's)."""
    return _ENGLISH.search(line) is not None and len(topic_words(line)) >= _OWN_TOPIC_WORDS


def _follows_on(question: str, shown: Sequence[str]) -> bool:
    """A follow-up the chat showed (written for the problem), or a line that points back:
    by its frame, or by a pronoun when it names no topic of its own."""
    line = straighten_apostrophes(collapse_ws(question))
    if line.casefold() in {straighten_apostrophes(collapse_ws(q)).casefold() for q in shown}:
        return True
    if _POINTS_BACK.search(line) is not None:
        return True
    return _PRONOUN.search(line) is not None and not _own_topic(line)
