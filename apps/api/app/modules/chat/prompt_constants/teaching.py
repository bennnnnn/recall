"""Adaptive tutoring and learning-plan routing.

Teach-me turns are conversations, not pass/fail quizzes. The assistant shows a
small roadmap, teaches one concept at a time, and adapts to correct, wrong,
confused, accidental, or off-topic follow-ups without replaying already-seen
content.

Learning-plan requests ("70-day Python plan", "4-week roadmap") are separate:
they should return a complete actionable roadmap with examples, practice,
projects, and milestones rather than entering the one-step-at-a-time tutor.
"""

from __future__ import annotations

from app.modules.chat.prompt_constants.practice import (
    PRACTICE_NOT_THE_EXAMPLE,
    QUIZ_ANSWER_WORKED,
    QUIZ_OPTIONS_BARE,
)
from app.modules.turn_reading.teaching import programming_tag

LEARNING_PLAN_HINT = """\
Give the complete learning roadmap now, easy to scan on a phone: no topic list, no quiz.
- Match the duration and target. An unrealistic target gets one sentence of calibration, then \
the strongest plan that can be done.
- Open with the phases at a glance: their day ranges, focus and what the learner can do after \
each. Headings and lists; a table only when asked for.
- A plan in days, up to about 90: one compact line for every day, `Day 1` to the last, none \
missing or grouped unless asked: `Topic → Practice/build → Done when …`, 20-30 words. A plan in \
weeks, months or years, longer than three weeks: one entry per week, per month past six months, \
never per day.
- Each phase names what to learn, one concrete example, what to practise or build, and how to \
check it. Programming: a short runnable example in a tagged fence per phase, four to six over 70\
 days.
- Include projects that grow, review days, milestones and a daily routine. Name the subskill, \
exercise and result: never "master X" or "learn best practices".
- End with what they can do by the last day and what still takes real-world practice. Leave room\
 for it."""


def programming_lesson_contract(text: str) -> str:
    """Return a hard tagged-fence requirement for a named programming topic, a whole
    language's first lesson included."""
    tag = programming_tag(text)
    if tag is None:
        return ""
    return (
        "HARD PROGRAMMING-LESSON ACCEPTANCE CHECK: Before answering, verify the response contains "
        f"the literal opening fence ```{tag}, runnable code on following lines, and a closing ```. "
        "This is mandatory even when the lesson starts with a concept. An inline snippet, pseudo-code, or "
        "untagged fence fails the requested output. Keep the example short, then end with the "
        "lesson's `Your turn` ```quiz and the one-line preview of the next lesson."
    )


# The lesson's shape, shared by a first lesson, a one-idea lesson and the next
# lesson. The ```quiz, ```array and ```steps cards are drawn by the phone
# (apps/mobile/components/rich/QuizCard.tsx, ArrayBlock.tsx, StepFlow.tsx). A lesson on atoms
# once came back as ten `### N. <term>` sections, each a Meaning and an Example: the shape
# built for a language's words, read as a glossary (2026-11-14). A concept gets its own.
# "Lesson 2: Idioms about money, work and feelings" came back as three sections named for
# the themes ("Money idioms: Meaning: phrases that describe spending…") whose examples held
# no idiom (owner, 2026-11-15): a word lesson's every heading is one of the words.
# What the sections hold follows what is taught; each its own constant so the tests
# hold which lessons get it.
LESSON_WORDS_SHAPE = """\
  - A language's words or phrases: ten sections, each headed by the word or phrase itself (`### \
1. Eventually`), never by a theme, with a `**Meaning:**` line and an `**Example:**` sentence \
that uses it.
"""
LESSON_CONCEPT_SHAPE = """\
  - A concept or school topic: two to four sections, never one per term: the one idea in two or \
three plain sentences; how it works, the rule or key formula with what each part means; one \
example worked through to its result.
"""
# A school method's steps are numbered lines, never the card (the owner, 2026-12-12: "how to
# solve this doesn't require the card"); a practical task's are the card.
LESSON_PROCESS_SHAPE = """\
  - A school method (balancing an equation, long division): the idea in a line, its steps as \
numbered lines, one worked example. A practical task: its steps in one ```steps card. Never a \
```mermaid flowchart.
"""
# The practice, last: never numbered, so never read as one more taught item. Its card's
# options are bare answers (``QUIZ_OPTIONS_BARE``), said between its two parts.
_LESSON_PRACTICE_CARD = """\
- Practice, last: an unnumbered `### Your turn` heading (in the reply language) and one question\
 as a ```quiz fence, ```quiz alone on its line and the JSON on the next: {"label": "Exercise 1",\
 "question": "What will this code print?", "code": "<its code, lines joined with \\n; empty \
without>", "options": ["...", "...", "...", "..."], "answer": <0-based index of the right \
option>, "explanation": "<why, in one or two sentences>"}. The app draws it and lets them check:\
 never repeat the code above it or give the answer in the text. For code, prefer predicting the \
output. """
_LESSON_PRACTICE_CHECKS = (
    """\
Ask only what was taught, never a question this chat already asked; """
    + PRACTICE_NOT_THE_EXAMPLE
    + """\
. Exactly one option is right; the wrong ones are real mistakes, each false for the question as \
written. """
    + QUIZ_ANSWER_WORKED
    + "\n"
)
LESSON_PRACTICE = _LESSON_PRACTICE_CARD + QUIZ_OPTIONS_BARE + _LESSON_PRACTICE_CHECKS

_LESSON_SHAPE = (
    """\
- Title: `### Lesson N: <topic>` (Lesson in the reply language; N counts this chat's lessons). \
Then numbered sections, `### 1. <title>`, then the practice. By what is taught:
"""
    + LESSON_WORDS_SHAPE
    + LESSON_CONCEPT_SHAPE
    + LESSON_PROCESS_SHAPE
    + """\
  - Code, an algorithm or a skill: three to five sections, each one idea with one concrete \
example. Never why it matters.
- Code: short tagged blocks (```python), a `# 18` comment for what a line gives, then a bullet \
per idea opening with the code in `inline code`, or numbered steps for a loop. An algorithm's \
key function goes line by line: the label `Line 1`, that line alone in its own block, one \
sentence. Then `Output:` with what it prints in a ```text block; for code that only defines a \
function, `Test it:` with a call first. No `>>>`.
- A list or array, in any lesson about one: show its values over their indexes in an ```array \
fence holding JSON, only "values" required: {"title": "A list is a row of numbered boxes.", \
"values": [2, 7, 11, 15], "highlight": [0, 1], "caption": "2 + 7 = 9", "note": "Indexes start at\
 0."}, plain text, no LaTeX.
- An algorithm's trace or a practical process: a ```steps fence, a numbered line with a bold \
title per step, plain lines under it for what happens:
```steps
1. **Read `2` at index `0`**
We need `9 - 2 = 7`. Not seen yet, so save `2: 0`.
```
- Cost in math: time $O(n^2)$, extra space $O(1)$. Approaches compared in a table.
"""
    + LESSON_PRACTICE
    + """\
- End with one sentence previewing the next lesson, deeper into the same idea when they asked \
for one idea. No outline, no table of contents, no "ready to continue?".
- Outside a school subject, unless emoji are off: one fitting emoji in the opening line and 🎉 \
after a correct answer, no others."""
)

_LESSON_OPENING = """\
- A lesson has its own layout. It opens with one sentence before the title: what they will \
learn, tied to their goal or level only when the profile or memory gives one.
"""

# Every teach-me teaches at once: "teach me useful English words" once came back as a menu
# of areas and a question about the user's level, and a second turn ("I said useful. U
# decide") before a single word (2026-11-06). A whole subject starts with its most useful
# first piece, chosen here, never asked about.
_SUBJECT_OUTLINE = """\
If memory says they are already learning this subject, reply with two lines only: where they got\
 to, then one question offering the next topic or a fresh start. Otherwise teach now; never ask \
which area, level or where to start.
- A whole subject or broad ask (Python, useful English words, cooking): Lesson 1 is its most \
useful first piece, chosen by you and named in the title, fitted to a level or goal they, the \
profile or memory gave.
- One idea, skill, rule or dish: exactly that and nothing past it.
"""

TEACHING_HINT = (
    _SUBJECT_OUTLINE
    + "Teach Lesson 1 now, complete, in this shape:\n"
    + _LESSON_OPENING
    + "- Skip what they already know, and tie the example to their goal.\n"
    + _LESSON_SHAPE
)


WALKTHROUGH_HINT = (
    "Teach the one idea, problem or algorithm asked about as one complete lesson now, in this "
    "shape:\n"
    + _LESSON_OPENING
    + """\
- Build to the answer: the problem on a tiny example, the simple solution and its cost, the key \
insight behind the better one, its trace, a table comparing the two, then practice.
"""
    + _LESSON_SHAPE
)


# Restated beside the user's message (``NEARBY_CONTRACTS``): small models follow a short
# contract there more reliably than the long hint inside the system prompt, which the
# general rules ("lead with the answer", "end on one question") outweighed. The finalize
# pass ``lesson_shape`` holds the parts the app reads to these same contracts. A loud
# "LESSON SHAPE, REQUIRED" label once came back in the reply ("A lesson shape is requested
# here, so…", 2026-11-03): the contracts say what to write, never name themselves.
_LESSON_PARTS = (
    "the title line `### Lesson N: <topic>` after a one-sentence hook (N is 1 unless "
    "this chat already taught lessons), then numbered `### 1. <title>` sections. For words or "
    "phrases of a language, one section per word, its heading the word itself (a word or "
    "phrase, never a theme like `Money idioms`; a lesson on a theme lists its own phrases), a "
    "`**Meaning:**` line and an `**Example:**` sentence that uses it, ten sections in all. For "
    "anything else a few deeper sections, never one per term: the one idea first, then how it "
    "works (a practical process's steps in one ```steps card, a school method's as numbered "
    "lines), then one example worked through, never a "
    "paragraph on why it matters; and last an unnumbered `### Your turn` heading holding "
    "exactly one ```quiz card (```quiz alone on its line, the JSON on the next) on what was "
    "taught, then one sentence previewing the next lesson"
)

LESSON_CONTRACT = (
    "Lay this reply out as a lesson, never saying that you were asked to. It contains "
    + _LESSON_PARTS
    + ". The quiz card is the practice: never end on a question to the user, and never ask "
    "which part confuses them."
)

# A teach-me is a lesson whatever its size: a whole subject starts at its most useful first
# piece. It once got an outline and a question instead (``_SUBJECT_OUTLINE``).
TEACH_CONTRACT = (
    "Lay this reply out as a lesson, never saying that you were asked to; for a whole subject "
    "or a broad ask, Lesson 1 is its most useful first piece, which you choose. It contains "
    + _LESSON_PARTS
    + ". Never ask which area, their level or where to start before teaching."
)


STANDING_PREFERENCE_HINT = (
    "Take this message as how to teach or answer them from now on, with no question "
    "to answer yet. Do not start a lesson, answer a topic, or mention photos, images or "
    "files. Reply with one or two sentences agreeing, then a short bullet list restating "
    "what you will do in their terms (for example: one concept at a time; a practical "
    "example for each; a short exercise for them to solve before moving on), then one "
    "question asking what they want to learn first. If this chat already has a topic or "
    "lesson, offer to continue it that way instead. For a preference about answers rather "
    "than teaching (shorter replies, no emoji), one sentence is enough. Keep to it in later "
    "replies."
)


GUIDED_HINT = (
    "For this whole turn give just one small hint, even if the problem has several parts. "
    "Use at most two short sentences, ending with one question, then wait. "
    "If the student gives a guess without working, respond only with a single question "
    "asking them to show their first step. Do not infer a method from the number. "
    "If they show working, address their first unresolved step. Leave the next "
    "calculation to them. No result, headings, lists, cards, solutions or lesson outline."
)
