"""Finalize pass: a lesson reply carries its title and practice card, an outline its topics
and closing question, whatever the model wrote.

The app reads both shapes back. A lesson is ``### Lesson N: <topic>`` and a ```quiz card
(``lesson_flow.lesson_step``): the next turn grades the card and teaches Lesson N+1, and the
chat's "Learning X: reached Lesson N" memory line is written from the title. An outline ends
on its question, and the next turn starts Lesson 1 from the learner's pick.

The prompt asks for both (``TEACHING_HINT``, ``WALKTHROUGH_HINT``, and the contract beside
the message), and prompts do not hold: in the behaviour battery (2026-11-02) "I don't
understand recursion" got a good explanation with no title and no card on every run, and
"teach me python" sometimes got only questions about the learner's level. So the server
holds the shape, for the turn whose prompt carried the lesson contract
(``lesson_layout.prompt_lesson_layout``):

- A walkthrough is a lesson, unless the reply only asks back in a few lines ("Can you paste
  the message?"): the model read the message as no topic, and there is nothing to practise.
  Found by its words alone, it is held only when the card's own model call reads the exchange
  as a lesson (``LessonPractice.teaches``): "good first cars that dont break down a lot" got
  "### Lesson 1: A lot" (maya#70, 2026-12-03); the call is asked even when the model wrote
  its own card, for its reading alone.
  A teach-me is a lesson when the reply teaches (a title, a card, code, numbered sections,
  or a long explanation with no topic list); a reply picking up a course memory has stays.
- A lesson missing its card gets one written from the lesson by a cheap model
  (``lesson_calls.lesson_practice``), under the lesson's own "Your turn" heading, which
  replaces the prose practice under it, or under a new one that replaces a closing question.
  A lesson missing its title gets ``### Lesson N: <topic>`` after its opening hook: the topic
  as the learner named it, N one past the chat's last lesson. Title and card land together
  or not at all: a call that fails leaves the reply as written.
- The next lesson (the turn after one, ``lesson_layout``'s "next"), and a wrong answer's
  retry of the same lesson ("retry"), get their missing card when the reply titles it: a reply without a title answered something else (a question, a
  cheat sheet) and stays as written.

A lesson's one card carries the label the prompt gives it (``LessonCopy.exercise``, "Exercise
1"): "teach me how to factor quadratics" in a chat whose earlier practice card was "Exercise 1"
got "### Lesson 1" over an "Exercise 2" card (live chat, 2026-12-08).

The practice heading is never numbered: "### 6. Your turn" after five taught sections read
as a sixth item of the lesson (the owner's chat, 2026-11-14). Any reply with a lesson title
gets its practice heading unnumbered, whichever turn wrote it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from app.modules.chat.lesson.lesson_blocks import (
    blocks,
    is_heading,
    is_list,
    is_paragraph,
    is_question,
    joined,
)
from app.modules.chat.lesson.lesson_calls import QuizCard, lesson_practice
from app.modules.chat.lesson.lesson_copy import PRACTICE_NAMES, LessonCopy, lesson_copy
from app.modules.chat.lesson.lesson_layout import prompt_lesson_layout
from app.modules.chat.quiz_cards import QUIZ_LANG, card_json
from app.modules.memory.courses import PROGRESS_LINE
from app.modules.turn_reading.lesson_flow import has_lesson_title, lesson_step, lesson_topic
from app.services.text.md_fence_scan import (
    Fence,
    block_end,
    iter_fences,
    map_fence_blocks,
    without_fences,
)

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

# A teach-me reply with no topic list and more prose than an outline's 150 words teaches.
_OUTLINE_MAX_WORDS = 150
# A reply this short that ends on a question asked back instead of teaching.
_ASKS_BACK_MAX_WORDS = 80
# A closing question longer than this is part of the lesson, not a sign-off.
_CLOSER_MAX_CHARS = 400
_NUMBERED_SECTION = re.compile(r"^\s{0,3}#{2,4}\s+\d{1,2}[.)]\s", re.MULTILINE)
# A heading's marks and section number, before its words.
_HEADING_NAME = re.compile(r"^#{1,6}\s+(?:\*\*)?(?:\d{1,2}[.)]\s+)?")
# What a practice heading asks, after its name: "Your turn — predict the output".
_PRACTICE_ASKS = re.compile(r"\s+[\u2014\u2013-]\s+|:\s+")
# A heading's section number: "### 6. Your turn" keeps "### " and "Your turn".
_SECTION_NUMBER = re.compile(r"^(\s{0,3}#{1,6}\s+(?:\*\*)?)\d{1,2}[.)]\s+")


# Fewer numbered items than this is no list of topics yet.
MIN_TOPICS = 3
_NUMBERED_ITEM = re.compile(r"^\s{0,3}\d{1,2}[.)]\s", re.MULTILINE)


def numbered_items(text: str) -> int:
    """How many numbered list items the reply has outside fences, bold names or not."""
    return len(_NUMBERED_ITEM.findall(without_fences(text, "")))


def _resumes_a_lesson(state: FinalizeState) -> bool:
    """Memory says the learner is already on a lesson: the reply asks where to pick up
    ("Last time we got to dictionaries. Pick up with functions, or start over?")."""
    return any(
        isinstance(message.get("content"), str) and PROGRESS_LINE.search(message["content"])
        for message in state.ctx.prompt_messages
        if message.get("role") == "system"
    )


def teaches(text: str) -> bool:
    """A teach-me reply that is a lesson, not an outline of the subject."""
    if has_lesson_title(text) or any(True for _ in iter_fences(text)):
        return True
    prose = without_fences(text, "")
    if _NUMBERED_SECTION.search(prose):
        return True
    if numbered_items(prose) >= MIN_TOPICS:
        # An outline's words are in its list; a lesson with a short list ("1. Light
        # reactions, 2. Calvin cycle") still teaches in the paragraphs around it.
        return _words_outside_lists(prose) > _OUTLINE_MAX_WORDS
    return len(prose.split()) > _OUTLINE_MAX_WORDS


def _words_outside_lists(prose: str) -> int:
    return sum(len(part.split()) for part in blocks(prose) if not is_list(part))


def asks_back(text: str) -> bool:
    """A short reply with no fence or heading that ends on a question: it asked instead of
    teaching."""
    parts = blocks(text)
    if len(text.split()) > _ASKS_BACK_MAX_WORDS or any(True for _ in iter_fences(text)):
        return False
    return bool(parts) and is_question(parts[-1]) and not any(map(is_heading, parts))


def next_lesson_number(recent: Sequence[Any] | None, *, redoing: Any = None) -> int:
    """One past the highest lesson this chat has taught.

    ``recent`` is read before this turn's message is saved, so its last reply is the one
    before this turn: every reply counts but the one a regenerate redoes (``redoing``, its
    message id). Counting only replies before the last user row restarted at Lesson 1.
    """
    taught = [
        lesson_step(content)
        for message in recent or []
        if getattr(message, "role", None) == "assistant"
        and (redoing is None or getattr(message, "id", None) != redoing)
        and isinstance(content := getattr(message, "content", None), str)
    ]
    return max((n for n in taught if n is not None), default=0) + 1


def with_title(text: str, title: str) -> str:
    """``title`` after the opening hook (a first paragraph), else first."""
    parts = blocks(text)
    at = 1 if len(parts) > 1 and is_paragraph(parts[0]) else 0
    return joined([*parts[:at], title, *parts[at:]])


def _card(quiz: QuizCard, copy: LessonCopy) -> str:
    body = json.dumps({"label": copy.exercise, **quiz.model_dump()}, ensure_ascii=False)
    return f"```quiz\n{body}\n```"


def _is_practice_heading(block: str) -> bool:
    """The practice's own heading, with what it asks or not: "### Your turn — predict the
    output"; "### Your turn to think about stack depth" is a section of its own."""
    if not is_heading(block):
        return False
    name = _heading_name(block)
    return _PRACTICE_ASKS.split(name, maxsplit=1)[0].strip() in PRACTICE_NAMES


def with_practice(text: str, quiz: QuizCard, copy: LessonCopy) -> str:
    """The card last, under the lesson's practice heading."""
    parts = blocks(text)
    own = [i for i, part in enumerate(parts) if _is_practice_heading(part)]
    if own:
        # The card takes the place of the prose practice under the heading; the sections
        # after it ("Common mistakes", a closing note under its own heading) stay.
        at = own[-1]
        end = next((j for j in range(at + 1, len(parts)) if is_heading(parts[j])), len(parts))
        return joined([*parts[: at + 1], _card(quiz, copy), *parts[end:]])
    if parts and is_question(parts[-1]) and len(parts[-1]) <= _CLOSER_MAX_CHARS:
        parts = parts[:-1]
    return joined([*parts, f"### {copy.your_turn}", _card(quiz, copy)])


def unnumbered_practice(text: str) -> str:
    """A lesson's practice heading without its number: "### 6. Your turn" is "### Your turn"."""
    if not has_lesson_title(text):
        return text
    parts = blocks(text)
    if not any(_is_practice_heading(part) and _SECTION_NUMBER.match(part) for part in parts):
        return text
    return joined(
        [_SECTION_NUMBER.sub(r"\1", part) if _is_practice_heading(part) else part for part in parts]
    )


def labelled_card(text: str, copy: LessonCopy) -> str:
    """A titled lesson's one card under the practice label (the module docstring)."""
    if not has_lesson_title(text):
        return text
    if sum(1 for fence in iter_fences(text) if fence.closed and fence.lang == QUIZ_LANG) != 1:
        return text

    def replace(fence: Fence, body: str) -> str:
        original = text[fence.start : block_end(text, fence)]
        card, _mended = card_json(body)
        if card is None or not card.get("question") or card.get("label") == copy.exercise:
            return original
        opener = text[fence.start : fence.body_start]
        closer = text[fence.body_end : block_end(text, fence)]
        labelled = json.dumps({**card, "label": copy.exercise}, ensure_ascii=False)
        return f"{opener}{fence.opener.prefix}{labelled}\n{closer}"

    return map_fence_blocks(text, replace, lang=QUIZ_LANG)


def _folded(name: str) -> str:
    return " ".join(name.casefold().split())


def _heading_name(heading: str) -> str:
    """A heading's own words: no #s, no section number, no closing colon or mark, so
    "### 2. Your turn:" names "your turn" and "### Why your turn matters" does not."""
    return _folded(_HEADING_NAME.sub("", heading.strip()).rstrip(" :!.?*"))


async def hold_lesson(
    state: FinalizeState, text: str, copy: LessonCopy, *, by_words: bool = False
) -> str:
    """The pass's lesson step: the missing title and card, both or neither. ``by_words``: only
    the message's words made it a lesson (a walkthrough), so the card's own call decides
    whether the exchange is one (``LessonPractice.teaches``)."""
    titled = has_lesson_title(text)
    quizzed = any(fence.lang == "quiz" for fence in iter_fences(text))
    if titled and quizzed:
        return text
    # A walkthrough by its words alone, untitled: the card's call reads whether the exchange
    # is a lesson, also when the model wrote its own card (review of #2757).
    asks = not quizzed or (by_words and not titled)
    practice = await lesson_practice(state) if asks else None
    if not quizzed and practice is None:
        return text
    if by_words and not titled and practice is not None and not practice.teaches:
        return text
    if not titled:
        topic = lesson_topic(state.ctx.user_message_content) or (practice and practice.topic)
        if not topic:
            return text
        backup = state.ctx.regenerate_backup
        number = next_lesson_number(
            state.ctx.recent_messages, redoing=backup.message_id if backup else None
        )
        text = with_title(text, f"### {copy.lesson} {number}: {topic}")
    if quizzed or practice is None:
        return text
    return with_practice(text, practice.quiz, copy)


async def hold_lesson_shape(state: FinalizeState) -> str:
    """Pass entry: the reply to a lesson or teach-me turn in the shape the app reads."""
    text = state.text
    if (
        not state.settings.lesson_shape_enabled
        or state.server_text
        or state.was_cancelled
        or not text.strip()
    ):
        return text
    text = unnumbered_practice(text)
    layout = prompt_lesson_layout(state.ctx.prompt_messages)
    if layout is None or (layout in ("next", "retry") and not has_lesson_title(text)):
        return text
    user = state.ctx.user
    copy = lesson_copy(state.ctx.user_message_content or "", user.locale if user else None)
    # Every teach-me is a lesson: a short one is still held to the lesson's shape, never
    # turned into an outline ending "where would you like to start?". Only a reply that asks
    # where to pick up a course memory has stays as written.
    if layout == "teaching" and not teaches(text) and _resumes_a_lesson(state):
        return text
    # A reply that only asks back ("What would you like to learn?") stays as written: a
    # practice card under it would quiz nothing.
    if layout in ("walkthrough", "teaching") and asks_back(text):
        return text
    held = await hold_lesson(state, text, copy, by_words=layout == "walkthrough")
    return labelled_card(held, copy)
