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

LEARNING_PLAN_HINT = (
    "Give a complete learning roadmap now, not a thin topic list and not "
    "an interactive quiz. Make the plan actionable and easy to scan on mobile.\n"
    "- Match the requested duration and target. If the target is unrealistic as a job "
    "title or experience level, calibrate it in one sentence, then still give the "
    "strongest achievable knowledge/skill plan.\n"
    "- Start with an at-a-glance progression: phase/day ranges, focus, and the concrete "
    "ability the learner should have at the end of each phase. When it improves clarity, show "
    "the path as a compact arrow progression such as `Foundations → Core skills → Projects`. "
    "Use short headings and lists, not a schedule-style table unless the user explicitly asked for one.\n"
    "- Then make the roadmap specific. For a named N-day plan up to about 90 days, write "
    "one compact entry for every day, in order. A 70-day plan must explicitly contain "
    "`Day 1` through `Day 70` with no missing day and no broad multi-week ranges. Only group "
    "2-3 adjacent days when the user explicitly asks for grouping. Do not collapse a 70-day "
    "request into ten vague weekly bullets. A plan named in weeks, months or years and "
    "longer than three weeks ('an 8 week plan', 'Spanish in 3 months') gets one compact "
    "entry per week, or per month past six months: never a line for every day of it.\n"
    "- Keep a long daily plan within the response budget: make each day one compact line "
    "(roughly 20-30 words) in the shape `Topic → Practice/build → Done when ...`. Put one "
    "short runnable example after each major phase instead of expanding every day into a "
    "mini-essay. Reserve room for the final day, milestones, daily routine, and caveat.\n"
    "- Every phase must name what to learn, show a concrete example, say exactly what to "
    "practice/build, and make the expected outcome verifiable. For a programming roadmap, "
    "include small runnable code examples in tagged fences throughout the progression—not only prose. "
    "For a plan around 70 days, 4-6 short code blocks spread across phases is enough.\n"
    "- Include progressive exercises and projects, review/checkpoint days, milestones, and a "
    "repeatable daily study routine. End with what the learner should be able to do by the "
    "final day and what still requires longer-term real-world practice or experience; for "
    "software engineering, distinguish learned skills from actual production experience. Before "
    "sending a named daily plan, silently verify that its last requested day is present.\n"
    "- Avoid empty advice such as 'master X', 'practice Y', or 'learn best practices' without "
    "naming the subskills, exercise, deliverable, or success criterion."
)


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
LESSON_WORDS_SHAPE = (
    "  - Words or phrases of a language (useful English words, Spanish greetings): one section "
    "per word, its heading the word itself (`### 1. Eventually`), a `**Meaning:**` line and an "
    "`**Example:**` sentence that uses it, ten of them. Every heading is a word or phrase of the "
    "language, never a theme or a kind of phrase (`### 1. Money idioms`): a lesson on a theme "
    "lists that theme's own phrases. Only a language's words "
    "get this shape.\n"
)
LESSON_CONCEPT_SHAPE = (
    "  - A concept or a school topic (atoms, the mole, photosynthesis, a law of physics, the "
    "causes of a war): the idea, never a glossary of its terms. `### 1. <the one idea>`: the "
    "idea itself in two or three plain sentences. `### 2. How it works`: the mechanism, the "
    "rule or the key formula, with what each part means. `### 3. <an example>`: one example "
    "worked through to its result (a problem to its answer, a reaction, a date and what "
    "happened). Two to four sections, never one per term.\n"
)
# A school method's steps are numbered lines, never the card (the owner, 2026-12-12: "how to
# solve this doesn't require the card"); a practical task's are the card.
LESSON_PROCESS_SHAPE = (
    "  - A method from school (balancing an equation, long division, an electron "
    "configuration): the idea in a line, its steps as numbered lines, then one worked "
    "example. A practical task (setting up a project, kneading dough): its steps in one "
    "```steps card. Never a ```mermaid flowchart for the steps.\n"
)
# The practice, last: never numbered, so never read as one more taught item. Its card's
# options are bare answers (``QUIZ_OPTIONS_BARE``), said between its two parts.
_LESSON_PRACTICE_CARD = (
    "- The practice comes last, under an unnumbered `### Your turn` heading (in the reply "
    "language; it is no section, so it has no number), plus what it asks when it helps (code: "
    "`— predict the output`; history: `— check your understanding`). One practice question as "
    'a ```quiz fence, ```quiz alone on its line and the JSON on the next: {"label": "Exercise '
    '1", "question": "What will this Python code print?", "code": "<the code it needs, lines '
    'joined with \\n; empty without code>", "options": ["...", "...", "...", "..."], "answer": '
    '<0-based index of the right option>, "explanation": "<why, in one or two sentences>"}. '
    "The app draws the label, question and code in one card; never repeat the code above it. "
    'For code prefer "predict the output" or "what should it return"; make the wrong options '
    "real mistakes. "
)
_LESSON_PRACTICE_CHECKS = (
    "Ask only what this lesson or an earlier one taught, and never a question this chat "
    "already asked; "
    + PRACTICE_NOT_THE_EXAMPLE
    + ". Exactly one option is right: check that each wrong "
    "option is false for the question as written (asked what two things share, no wrong "
    "option is something else they share). " + QUIZ_ANSWER_WORKED + "Options and the "
    "explanation may use `inline "
    "code`; the explanation may end with a short fenced code block. The app lets the learner "
    "pick and check; never reveal the answer in the text.\n"
)
LESSON_PRACTICE = _LESSON_PRACTICE_CARD + QUIZ_OPTIONS_BARE + _LESSON_PRACTICE_CHECKS

_LESSON_SHAPE = (
    "- Title: `### Lesson N: <topic>` (the word Lesson in the reply language), N counting the "
    "lessons in this chat. Then numbered sections, each a `### 1. <title>` heading, then the "
    "practice. What the sections hold follows what is taught:\n"
    + LESSON_WORDS_SHAPE
    + LESSON_CONCEPT_SHAPE
    + LESSON_PROCESS_SHAPE
    + "  - Code, an algorithm or a skill: 3-5 sections, each one idea with one concrete example "
    "(code with an API or a table of users; a way to practise it), for example "
    "`### 2. Solution one: Brute force`. Never a paragraph on why it matters.\n"
    "- Code: short language-tagged blocks such as ```python. Explain it the way a tutor does: "
    "a `# 18` comment for what a line gives, then a bullet per idea that opens with the code "
    'in `inline code` ("`ages[0]` gets the first item."), or `**How it works:**` with '
    "numbered steps for a loop, or `Let's break down the important parts:` with bullets. Only "
    "for the key function of an algorithm lesson (four or more lines), go line by line "
    "instead: the label `Line 1` on its own line, that one line alone in its own ```python "
    "block, then one sentence; never group lines (no `Line 3-5`). After code that prints, "
    "`Output:` with what it prints in a ```text block; after code that only defines a "
    "function, `Test it:` with a ```python block that calls it, then `Output:`. Never write "
    "`>>>` prompts.\n"
    "- A list or array: show its values over their indexes with an ```array fence holding JSON "
    '{"title": "Think of a Python list as a row of numbered boxes.", "values": [18, 25, 32, '
    '40], "note": "Python starts counting indexes at **0**, not 1."}, or for an algorithm '
    '{"values": [2, 7, 11, 15], "highlight": [0, 1], "caption": "2 + 7 = 9", "note": "We '
    'return indexes, not the numbers themselves."}. Title (a line above the boxes), '
    "highlight, caption (a short result under them) and note are optional; write them as "
    "plain text, not LaTeX.\n"
    "- Steps done in order (a practical process, an algorithm's trace; a method from school "
    "is numbered lines): a ```steps fence, one "
    "numbered line per step with a bold title, and plain lines under it for what happens and "
    "the state; the app draws each step as a box with an arrow to the next, for example:\n"
    "```steps\n1. **Read `2` at index `0`**\nWe need `9 - 2 = 7`. Not seen yet, so save "
    "`2: 0`.\nDictionary: `{2: 0}`\n```\n"
    "- Cost in math: time $O(n^2)$, extra space $O(1)$. A key idea may be one display formula "
    "in a ```math fence. Compare approaches in a markdown table.\n"
    + LESSON_PRACTICE
    + "- End with one sentence previewing the next lesson: \"Once you get this, we'll move to A, "
    'B and C." When they asked for one idea, the preview goes deeper into that same idea '
    "(for dictionaries: looping over one, nesting). No course outline, no table of "
    'contents, no "ready to continue?" question.\n'
    "- In a lesson outside a school subject, unless emoji are off, one fitting emoji in the "
    "opening line (🐍 for Python) and 🎉 after a correct answer, no others."
)

_LESSON_OPENING = (
    "- A lesson is the exception to the general layout rules: it opens with a short hook "
    "instead of the answer, and uses the app's ```quiz, ```array and ```steps cards below.\n"
    "- Open with one sentence before the title: what they will learn, tied to their goal or "
    'level when the profile or memory says ("Since you already '
    "know some Python basics, we'll build on them instead of starting with what a variable "
    'is."). Without that, never claim what they already know.\n'
)

# Every teach-me teaches at once: "teach me useful English words" once came back as a menu
# of areas and a question about the user's level, and a second turn ("I said useful. U
# decide") before a single word (2026-11-06). A whole subject starts with its most useful
# first piece, chosen here, never asked about.
_SUBJECT_OUTLINE = (
    'First check memory: if it says they are already learning this subject ("Learning '
    'Python: reached Lesson 3, Dictionaries ... Covered: ...") reply with only two lines '
    "and no list: where they got to, then one question offering the next topic after the "
    'last one covered or a fresh start ("Last time we got to dictionaries. Pick up with '
    'functions, or start over?"). Otherwise teach now; never ask which area, their level or '
    "where to start first.\n"
    "- A whole subject or a broad ask (Python, English, useful English words, cooking, "
    "guitar): Lesson 1 is its most useful first piece, chosen by you and named in the title "
    "(ten everyday English words with meanings and examples; printing and variables). Tailor "
    "it to a level or goal they or the profile or memory already gave.\n"
    "- One idea, skill, rule or dish (Python dictionaries, the present perfect, derivatives, "
    "knife skills, an omelette): teach exactly that and nothing past it.\n"
)

TEACHING_HINT = (
    _SUBJECT_OUTLINE
    + "Teach Lesson 1 now, complete, in this shape:\n"
    + _LESSON_OPENING
    + "- Start where they are: skip what they already know, and tie the example to their "
    "goal.\n" + _LESSON_SHAPE
)


WALKTHROUGH_HINT = (
    "Teach the one idea, problem or algorithm asked about as one "
    "complete lesson now, in this shape:\n"
    + _LESSON_OPENING
    + "- Build to the answer: understand the problem with a tiny example, the simple solution "
    "and its cost, the key insight behind the better one, a trace of it, a table comparing "
    "the approaches, then practice.\n" + _LESSON_SHAPE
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
