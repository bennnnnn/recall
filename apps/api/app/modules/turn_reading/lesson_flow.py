# ruff: noqa: RUF001
"""Where a lesson stands: its step, its titles, the subject a message asks to learn."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from app.modules.turn_reading.teaching import (
    _TEACH_TURN,
    is_teaching_request,
)
from app.modules.turn_reading.walkthrough import walkthrough_topic
from app.services.text.md_fence_scan import iter_fences
from app.services.text.text_normalize import collapse_ws, straighten_apostrophes

# "### Lesson 2: Dictionaries": a heading with the word Lesson in an app
# language and the lesson's number. "Day 1", "Part 2" and "Step 3" are plans,
# parts and how-tos, not lessons. Every word ``chat.lesson.lesson_copy`` writes is one of these
# (``test_lesson_copy_reads_back``).
_LESSON_WORDS = r"lesson|lecci[oó]n|le[cç]on|li[cç][aã]o|aula|урок|ders|ትምህርት|पाठ"


# An emoji or bold marks may open it: "### 🧪 Lesson 3: Moles" was read as no lesson, and the
# chat's next "ok next" as no lesson's (the owner's chat, 2026-11-14). Spaces and tabs only,
# never a line break: from every line's start a ``\s*`` ran on over the blank lines after it,
# 6.2 s on a reply of 32,000 of them (review, 2026-11-14), and every reply is read at finalize.
# A subject's name may stand before the word: "## SQL Lesson 3: LIKE and IN" was read as no
# lesson (the owner's long chat, 2026-12-13), so its next turn lost the lesson. Up to two
# short words, each bounded, so the run never backtracks far. A word that says what kind of
# lesson it is, or where it stands, names no subject: "## Key Lesson 1: Don't panic", "### Life
# Lesson 3", "## Review of Lesson 4" are advice and recaps (review of #3042).
_NO_SUBJECT = (
    r"(?!(?:key|life|big|biggest|main|important|real|quick|hard|tough|valuable|before|after|"
    r"of|review|recap|final|last|next|previous|first|my|your|the|a|from|in|on)[ \t])"
)
_SUBJECT_BEFORE = r"(?:" + _NO_SUBJECT + r"[^\W\d_][\w+#.]{0,15}[ \t]+){0,2}"
_TITLE_OPENING = (
    r"^[ \t]*(?:#{1,4}[ \t]+|\*\*)[ \t]*(?:[^\w\s#]{1,4}[ \t]*)?"
    + _SUBJECT_BEFORE
    + r"(?:"
    + _LESSON_WORDS
    + r")[ \t]+"
)
_LESSON_TITLE = re.compile(
    _TITLE_OPENING + r"(\d{1,2})\s*[:.\-—–]",
    re.MULTILINE | re.IGNORECASE,
)


# The same heading with its topic: "### Lesson 2: Dictionaries" -> (2, "Dictionaries").
_LESSON_HEADING = re.compile(
    _TITLE_OPENING + r"(\d{1,2})\s*[:.\-—–]\s*(.+?)\s*\**\s*$",
    re.MULTILINE | re.IGNORECASE,
)


# Past this, the learner has slept on the last lesson: recall it before the next.
LESSON_RECAP_AFTER = timedelta(hours=20)


_QUESTION_MARKS = ("?", "？", "፧")


def has_lesson_title(text: str | None) -> bool:
    """True when a reply holds a lesson title ("### Lesson 2: Dictionaries")."""
    return bool(text and _LESSON_TITLE.search(text))


def lesson_step(text: str | None) -> int | None:
    """The number of the lesson an assistant reply taught, or None.

    A lesson ends on practice: a ```quiz card or a question after its title. A
    reply that only mentions "Lesson 2" in passing is not one.
    """
    if not text:
        return None
    found: int | None = None
    end = 0
    for match in _LESSON_TITLE.finditer(text):
        found, end = int(match.group(1)), match.end()
    if found is None or found < 1:
        return None
    rest = text[end:]
    quiz = any(fence.lang == "quiz" for fence in iter_fences(rest))
    if quiz or any(mark in rest for mark in _QUESTION_MARKS):
        return found
    return None


# A word lesson's section: its **Meaning:** line, the shape the lesson contract asks for.
_MEANING_LINE = re.compile(r"^\*\*Meaning:\*\*", re.MULTILINE)
_WORD_SECTIONS = 3


def lesson_teaches_words(messages: list[Any] | None) -> bool:
    """Whether the most recent assistant reply taught a language's words: three or more
    sections with a **Meaning:** line, the shape the lesson contract gives words alone."""
    for message in reversed(messages or []):
        if getattr(message, "role", None) != "assistant":
            continue
        content = getattr(message, "content", None)
        return isinstance(content, str) and len(_MEANING_LINE.findall(content)) >= _WORD_SECTIONS
    return False


def active_lesson_step(messages: list[Any] | None) -> int | None:
    """The lesson the most recent assistant reply taught, in an oldest-first window."""
    for message in reversed(messages or []):
        if getattr(message, "role", None) != "assistant":
            continue
        content = getattr(message, "content", None)
        return lesson_step(content if isinstance(content, str) else None)
    return None


def outline_awaits_pick(messages: list[Any] | None) -> bool:
    """True when the last reply answered a "teach me" with a subject outline, not a lesson.

    It ends on a question (where to start) and has no lesson title, so the
    next message picks a topic, gives a level or says "start".
    """
    rows = [
        m
        for m in messages or []
        if getattr(m, "role", None) in {"user", "assistant"}
        and isinstance(getattr(m, "content", None), str)
    ]
    if len(rows) < 2 or rows[-1].role != "assistant" or rows[-2].role != "user":
        return False
    reply: str = rows[-1].content
    if lesson_step(reply) is not None or _LESSON_TITLE.search(reply):
        return False
    return is_teaching_request(rows[-2].content) and any(m in reply for m in _QUESTION_MARKS)


def lesson_after_gap(messages: list[Any] | None, now: datetime | None = None) -> bool:
    """True when the last reply in the window was sent ``LESSON_RECAP_AFTER`` or more ago."""
    for message in reversed(messages or []):
        if getattr(message, "role", None) != "assistant":
            continue
        sent = getattr(message, "created_at", None)
        if not isinstance(sent, datetime):
            return False
        sent = sent if sent.tzinfo else sent.replace(tzinfo=UTC)
        return (now or datetime.now(UTC)) - sent >= LESSON_RECAP_AFTER
    return False


def lesson_titles(text: str | None) -> list[tuple[int, str]]:
    """Each lesson heading in a reply, as (number, topic)."""
    return [
        (int(m.group(1)), m.group(2).strip(" *#"))
        for m in _LESSON_HEADING.finditer(text or "")
        if m.group(2).strip(" *#")
    ]


# What comes between "teach me" and the subject, and what ends the subject.
_SUBJECT_LEAD = re.compile(
    r"^(?:\s*(?:me|us|you|teach|learn|learning|study|to|about|on|in|more|some|"
    r"a\s+(?:bit|little)\s+(?:about|of)|the\s+basics\s+of|basics\s+of|"
    # "teach me lesson 2 of python": the course is Python.
    r"(?:lesson|part|chapter|unit)\s+\d+\s+(?:of|on|in))\b)+",
    re.IGNORECASE,
)


# The subject also ends where a schedule starts after it: a count of time or lessons
# closing the line or followed by its rate ("python 2 hours a day", "python 2 lessons a
# week"), or a count after in/for/over… ("python in 2 weeks", "chemistry for 30 minutes").
# Any other number is the subject's: "Python 3", "algebra 2 step by step", "the 7 times
# table", "the 12 days of Christmas", "multiplication by 10", "5 yoga poses".
def _subject_end() -> re.Pattern[str]:
    # Built here, not kept as a module string: the prompt-rule text reads those as copy.
    count = (
        r"\d+(?:\.\d+)?\s*(?:hours?|hrs?|minutes?|mins?|days?|weeks?|months?|lessons?|times?|"
        r"sessions?|classes|chapters?)"
    )
    return re.compile(
        r"[.?!,;:(]|\s(?:because|so|since|please|for\s+my|i'?m|i\s+am|and\s+i|"
        r"step[- ]by[- ]step|from\s+scratch|in\s+detail|"
        r"instead|now|today|tonight|tomorrow|again|too|as\s+well)\b|"
        rf"(?<!\bthe)\s{count}\b(?=\s+(?:a|an|per|each|every)\b|\s*$)|"
        rf"\s(?:in|within|over|for|every|each|per)\s+{count}\b",
        re.IGNORECASE,
    )


_SUBJECT_END = _subject_end()


_SUBJECT_MAX_WORDS = 6


def teach_subject(text: str | None) -> str | None:
    """What a teach-me asks to learn: "can you teach me Python, please" -> "Python"."""
    cleaned = collapse_ws(text or "")
    match = _TEACH_TURN.search(cleaned)
    if match is None:
        return None
    end = match.end()
    # "I want to know American history" ends its match on the subject's first letter.
    if end >= 2 and cleaned[end - 1].isalpha() and cleaned[end - 2].isspace():
        end -= 1
    return _named(_SUBJECT_LEAD.sub("", cleaned[end:]))


# Where a stuck or walkthrough topic ends: "recursion yet", "pointers in C at all".
_TOPIC_TAIL = re.compile(
    r"\s(?:to\s+me|for\s+me|at\s+all|yet|anymore|any\s+more|very\s+well|well)\s*$", re.IGNORECASE
)


def lesson_topic(text: str | None) -> str | None:
    """What a lesson request is about: "teach me Python" -> "Python", "I don't understand
    recursion" -> "Recursion", "walk me through two sum" -> "Two sum"."""
    cleaned = straighten_apostrophes(collapse_ws(text or ""))
    if subject := teach_subject(cleaned):
        return subject
    rest = walkthrough_topic(cleaned)
    return _named(_TOPIC_TAIL.sub("", _SUBJECT_END.split(rest, maxsplit=1)[0])) if rest else None


def _named(rest: str) -> str | None:
    """The topic at the start of ``rest``, capitalized, at most a few words."""
    words = _SUBJECT_END.split(rest.strip(), maxsplit=1)[0].split()[:_SUBJECT_MAX_WORDS]
    subject = " ".join(words).strip()
    return subject[:1].upper() + subject[1:] if subject else None
