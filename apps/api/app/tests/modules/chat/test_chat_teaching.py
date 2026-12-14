"""Teach-me turns run as a lesson, and the next turn continues it."""

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.chat.lesson.lesson_layout import steps_contract
from app.modules.chat.prompt.prompt_builder import build_prompt_messages
from app.modules.chat.prompt.prompt_format import _style_format_hints, layout_is_open
from app.modules.chat.prompt_constants import (
    COMPACT_RESPONSE_FORMAT_HINT,
    HOWTO_FORMAT_HINT,
    LEARNING_PLAN_HINT,
    PERSONAL_DISCLOSURE_HINT,
    SHORT_RESPONSE_FORMAT_HINT,
    STEPS_FORMAT_HINT,
    TEACHING_HINT,
    WALKTHROUGH_HINT,
    learning_plan_contract,
    programming_lesson_contract,
)
from app.modules.chat.prompt_constants.format import STEPS_CONTRACT
from app.modules.chat.prompt_constants.lesson_flow import OUTLINE_PICK_HINT, lesson_continue_hint
from app.modules.chat.prompt_constants.teaching import (
    LESSON_CONCEPT_SHAPE,
    LESSON_PRACTICE,
    LESSON_PROCESS_SHAPE,
    LESSON_WORDS_SHAPE,
)
from app.modules.conversation import chats_repository, messages_repository
from app.modules.turn_reading.lesson_flow import (
    active_lesson_step,
    lesson_step,
    outline_awaits_pick,
)
from app.modules.turn_reading.routing import is_lightweight_chat_turn
from app.modules.turn_reading.teaching import is_learning_plan_request, is_teaching_request
from app.tests.modules.chat.chat_test_support import system_prompt

LESSON_ONE = (
    "Let's learn Python dictionaries 🐍 — the structure behind every JSON body your API returns.\n\n"
    "### Lesson 1: Dictionaries\n\n"
    "### 1. Understand the idea\n\n"
    "A dictionary stores key-value pairs.\n\n"
    "```python\ncar = {'brand': 'Toyota', 'year': 2024}\nprint(car['brand'])\n```\n\n"
    "### 2. Your turn\n\n"
    "```quiz\n"
    '{"question": "What will this print?", "options": ["Toyota", "brand", "2024", "0"], '
    '"answer": 0, "explanation": "car[\'brand\'] reads the value under the key brand."}\n'
    "```\n\n"
    "Once you get this, we'll move to adding, updating and looping over keys."
)


@pytest.mark.parametrize(
    "text",
    [
        "Teach me python dictionary step by step",
        "can you teach me how photosynthesis works",
        "Help me learn SQL joins",
        "I want to learn recursion",
        "I'd like to learn Spanish verbs",
        "I would like to learn how derivatives work",
        "i wanna learn react hooks",
        "tutor me in chemistry",
        "become my tutor for Python",
        "act as my teacher for algebra",
        "teach me how to pass an L3 coding interview",
        "Give me a lesson on fractions",
        "a crash course in git",
        "Enséñame los diccionarios de Python",
        "apprends-moi les boucles en Python",
        "me ensina a usar listas",
        "научи меня python",
        "bana python sözlükleri öğret",
        "ፓይተን አስተምረኝ",
        "मुझे पायथन सिखाओ",
        "मुझे भिन्न सिखाइए",
        "मैं गिटार सीखना चाहता हूँ",
        # Learning a skill, not doing a task.
        "teach me how to code in python",
        "teach me how to use python dictionaries",
        "help me learn how to play chess",
        "teach me how recursion works",
        # A later "how to" is part of the topic, not the ask.
        "Teach me python dictionaries and how to loop over them",
    ],
)
def test_teaching_request_detected(text):
    assert is_teaching_request(text)


@pytest.mark.parametrize(
    "text",
    [
        "How to install python step by step",
        "Teach me how to install Docker",
        "teach me to set up a React project",
        "What is a python dictionary?",
        "Explain photosynthesis step by step",
        "Give me a 4-week roadmap to learn Python",
        "Help me understand this error",
        "Who was my teacher last year?",
        # Procedures keep the how-to steps, whatever the verb.
        "Teach me how to bake bread step by step",
        "teach me how to change a tire",
        "teach me how to tie a knot",
        "Can you teach me to cook?",
        "I want to learn how to cook",
        "Walk me through Python dictionaries",
        "Walk me through changing a tire",
        "Walk me through baking bread",
        "Walk me through filing my taxes",
        # Asking how to teach is no ask to be taught.
        "बच्चों को सिखाने का तरीका क्या है?",
        "",
    ],
)
def test_teaching_request_declines(text):
    assert not is_teaching_request(text)


@pytest.mark.parametrize(
    "text",
    [
        "70 days mastering python from beginner to senior level plan",
        "Give me a 70-day Python mastery plan",
        "Teach me Python in 70 days",
        "Teach me Python over the next 70 days",
        "Create a 70-day Python plan",
        "70-day roadmap for Python",
        "Give me a daily Python curriculum for 70 days",
        "Create a 12-week roadmap to learn backend engineering",
        "learning plan for SQL",
        "roadmap to master FastAPI",
        "Dame un plan de 4 semanas para aprender español",
        "पायथन सीखने के लिए 30 दिन का प्लान बनाओ",
        "Give me a 30 day plan to learn Spanish",
        "6 week study plan for the SAT",
        "I want to learn guitar in 3 months, make me a plan",
        # Named by subject or goal, not by "learn".
        "30 day plan for calculus",
        "8 week MCAT prep plan",
        "12 week plan to become a data analyst",
        "6 week Spanish plan",
        "Give me a 90 day plan to get good at chess",
        "training plan for my new hires",
    ],
)
def test_learning_plan_request_detected(text):
    assert is_learning_plan_request(text)


def test_only_a_programming_roadmap_ends_on_production_experience() -> None:
    assert "Production-experience note" in learning_plan_contract("30 day Python plan")
    spanish = learning_plan_contract("6 day Spanish plan")
    assert "Checkpoints and milestones" in spanish
    assert "Production" not in spanish


@pytest.mark.parametrize(
    "text",
    [
        "Teach me python dictionary step by step",
        "What is a dictionary?",
        "How to install Docker",
        "Explain recursion",
        "Give me a 30-day workout plan",
        "Create a 12-week business plan",
        "Make a 30-day launch plan for my app",
        "I started learning Python 3 days ago",
        "I've been studying Python for 8 weeks",
        "I studied Python for 70 days and now plan to apply for jobs",
        "Plan my day",
        # Plans for doing, not learning (2026-10-29: the Rome trip came back as a study
        # roadmap with a "Production-experience note").
        "Plan a 3 day trip to Rome for me",
        "Make me a 2 week itinerary for Japan",
        "plan my 2 week Japan trip",
        "plan a 2 week road trip",
        "a 3 day honeymoon plan in Bali",
        "Create a 16 week marathon training plan",
        "Give me a 7 day detox plan",
        "12 week weight loss plan",
        "6 month wedding plan",
        "4 week plan to move apartments",
    ],
)
def test_learning_plan_request_declines_non_plans(text):
    assert not is_learning_plan_request(text)


@pytest.mark.parametrize(
    "reply, expected",
    [
        (LESSON_ONE, 1),
        ("### Lesson 2: Loops\n\nWhat does it print?", 2),
        ("**Lesson 3: Functions**\n\nWhich one returns first?", 3),
        ("### Lección 2: Valores\n\n¿Qué imprime?", 2),
        ("### Leçon 2 — Accès\n\nQue affiche-t-il ?", 2),
        ("### Урок 4: Итог\n\nЧто выведет код?", 4),
        ("### पाठ 3: लूप\n\nयह क्या छापेगा?", 3),
        # German and Italian are no app language: no lesson is written in them.
        ("### Lektion 2: Werte\n\nWas gibt es aus?", None),
        ("### Lesson 1: A\n\ntext\n\n### Lesson 2: B\n\nWhich one?", 2),
        ('### Lesson 5: Sets\n\n```quiz\n{"question": "Pick one", "options": ["a", "b"]}\n```', 5),
        # An emoji or bold marks before the word: the owner's chat (2026-11-14) wrote
        # "### 🧪 Lesson 3: …", and the next "ok next" was read as no lesson's.
        ('### 🧪 Lesson 3: Moles\n\n```quiz\n{"question": "Pick one"}\n```', 3),
        ("### ⚖️ Lesson 4 — Ratios\n\nWhich one?", 4),
        ("### **Lesson 2: Dicts**\n\nWhat prints?", 2),
        ("### 💡 The one idea\n\nWhat is it?", None),
        # The subject before the word (the owner's long chat, 2026-12-13).
        ("## SQL Lesson 3: LIKE and IN\n\nWhich query?", 3),
        # Advice and recap headings name no subject (review of #3042).
        ("## Key Lesson 1: Don't panic\n\nReady?", None),
        ("## Life Lesson 3: Patience\n\nMake sense?", None),
        ("### Before Lesson 3: Setup\n\nReady?", None),
        ("## Review of Lesson 4: Joins\n\nGot it?", None),
        ("## Python Basics Lesson 4: Loops\n\nWhat prints?", 4),
        ("## Lesson plan for March\n\nReady?", None),
        # Plans, parts and how-tos are not lessons.
        ("### Day 1: Arrive\n\nReady for day 2?", None),
        ("### Step 2/6 — Accessing values\n\nWhat does it print?", None),
        # A lesson that ends without practice is a reference, not a step to continue.
        ("### Lesson 5: Recap\n\nYou're done.", None),
        ("We covered this in Lesson 2: loops?", None),
        ("### Lesson 0: Nothing?", None),
        ("The capital of France is Paris.", None),
        (None, None),
    ],
)
def test_lesson_step(reply, expected):
    assert lesson_step(reply) == expected


@pytest.mark.wall_clock
@pytest.mark.parametrize(
    "reply",
    ["\n" * 32_000, " \n" * 16_000, "**\n" * 16_000, "### 🧪\n" * 6_000, "### Lesson\n" * 5_000],
)
def test_a_title_is_read_in_one_pass_over_blank_lines(reply):
    """From each line's start ``\\s*`` ran on over the blank lines after it: 6.2 s on a reply
    of 32,000 newlines (review, 2026-11-14), and every reply is read at finalize."""
    started = time.perf_counter()
    assert lesson_step(reply + "### Lesson 2: Loops\n\nWhat prints?") == 2
    assert time.perf_counter() - started < 0.5


def test_active_lesson_step_reads_only_the_latest_assistant_reply():
    messages = [
        SimpleNamespace(role="user", content="Teach me dictionaries"),
        SimpleNamespace(role="assistant", content=LESSON_ONE),
        SimpleNamespace(role="user", content="red"),
    ]
    assert active_lesson_step(messages) == 1
    messages.append(SimpleNamespace(role="assistant", content="That lesson is now stopped."))
    assert active_lesson_step(messages) is None


def test_lesson_continue_hint_grades_the_practice_then_teaches_the_next_lesson():
    hint = lesson_continue_hint(2)
    assert "ALREADY SEEN Lesson 2" in hint and "Do not repeat Lesson 2" in hint
    assert '"Correct!"' in hint and '"Not quite"' in hint
    assert "then teach Lesson 3" in hint
    # A wrong answer tries the idea again first, under the same title (daniel#27, aisha#4).
    assert "Lesson 3 comes once they get one right" in hint


def test_lesson_continue_hint_handles_confusion_accidents_and_mode_switches():
    hint = lesson_continue_hint(2)
    assert "different way" in hint and "`### Lesson 2: ...` title" in hint
    assert "do not grade it" in hint
    assert "everything at once" in hint and "cheat sheet" in hint
    assert "without a greeting or an outline" in hint


def test_lesson_continue_hint_keeps_the_lesson_shape():
    hint = lesson_continue_hint(1)
    assert "```quiz" in hint and "```array" in hint and "```steps" in hint
    assert "`### Lesson N: <topic>`" in hint


def _hints(text, *, lesson=None, compact=False, outline_pick=False):
    return _style_format_hints(
        query_text=text,
        is_day_plan=False,
        minimal_personal_context=False,
        compact=compact,
        lesson=lesson,
        outline_pick=outline_pick,
    )


def test_teach_request_gets_a_lesson_not_a_howto():
    hints = _hints("Teach me python dictionary step by step")
    assert TEACHING_HINT in hints
    assert LEARNING_PLAN_HINT not in hints
    assert HOWTO_FORMAT_HINT not in hints


def test_explicit_teach_request_beats_comparison_layout():
    from app.modules.chat.prompt_constants import COMPARISON_FORMAT_HINT

    hints = _hints("Teach me the difference between Python vs Java")
    assert TEACHING_HINT in hints
    assert COMPARISON_FORMAT_HINT not in hints


def test_70_day_learning_plan_gets_complete_roadmap_policy():
    hints = _hints("70 days mastering python from beginner to senior level plan")
    assert LEARNING_PLAN_HINT in hints
    assert TEACHING_HINT not in hints
    joined = "\n".join(hints)
    assert LEARNING_PLAN_HINT in joined
    assert LEARNING_PLAN_HINT in joined
    assert LEARNING_PLAN_HINT in joined
    assert LEARNING_PLAN_HINT in joined
    assert LEARNING_PLAN_HINT in joined
    assert LEARNING_PLAN_HINT in joined
    assert LEARNING_PLAN_HINT in joined
    assert LEARNING_PLAN_HINT in joined


def test_programming_lesson_requires_a_tagged_code_example():
    joined = "\n".join(_hints("Teach me Python dictionaries step by step"))
    assert "language-tagged blocks" in joined
    assert "line by line" in joined
    assert "HARD PROGRAMMING-LESSON ACCEPTANCE CHECK" in joined
    assert "```python" in joined


@pytest.mark.parametrize("hint", [TEACHING_HINT, WALKTHROUGH_HINT])
def test_lesson_hints_follow_the_chatgpt_lesson_shape(hint):
    assert "### Lesson N: <topic>" in hint
    assert "`### 1. Eventually`" in hint
    assert "Your turn" in hint and "```quiz" in hint
    assert "```array" in hint and "```steps" in hint
    assert "$O(n^2)$" in hint
    assert "Once you get this, we'll move to" in hint
    assert "No course outline" in hint
    assert "Since you already know some Python basics" in hint
    assert "never group lines" in hint and "Never write `>>>` prompts" in hint
    assert "`Test it:`" in hint and "`Output:`" in hint and "`**How it works:**`" in hint
    assert '"caption": "2 + 7 = 9"' in hint and '"title": "Think of a Python list' in hint
    assert '"label": "Exercise 1"' in hint and '"code":' in hint


def test_named_daily_plan_gets_every_required_label_in_order():
    contract = learning_plan_contract("Create a 70-day Python plan")
    assert "exactly 70 separate Markdown lines" in contract
    assert "Day 1 | Day 2 | Day 3" in contract
    assert "Day 68 | Day 69 | Day 70" in contract
    assert contract.index("Day 1") < contract.index("Day 70")
    assert "### Checkpoints and milestones" in contract
    assert "Production experience takes longer than this roadmap." in contract
    assert "exactly five short runnable ```python code blocks" in contract
    assert "Day 14, Day 28, Day 42, Day 56, Day 70" in contract
    joined = "\n".join(_hints("Create a 70-day Python plan"))
    assert contract in joined


def test_a_plan_without_a_length_gets_no_label_contract():
    assert learning_plan_contract("Create a Python learning roadmap") == ""
    assert learning_plan_contract("a 3 year plan to learn medicine") == ""
    assert learning_plan_contract("Make me a week-by-week Python plan") == ""
    assert learning_plan_contract("a month-by-month plan to learn guitar") == ""


@pytest.mark.parametrize(
    ("text", "first", "last"),
    [
        # 2026-11-07: "an 8 week plan" came back as 56 day lines, "3 months" as 138 lines.
        ("make me an 8 week plan to learn guitar", "Week 1", "Week 8"),
        ("create a study plan for learning spanish in 3 months", "Week 1", "Week 13"),
        ("Create a 6-month Python plan", "Week 1", "Week 26"),
        ("120 day plan to learn data science", "Week 1", "Week 17"),
        ("a 1 year plan to learn japanese", "Month 1", "Month 12"),
        ("learn spanish in 9 months", "Month 1", "Month 9"),
        # Short enough to go day by day, whatever unit it was named in.
        ("help me learn french in 2 weeks", "Day 1", "Day 14"),
        # How often is not how long.
        ("i practice 4 days a week, plan to learn guitar in 3 months", "Week 1", "Week 13"),
        # Review of #2325: "twice a week" is how often, "week-by-week" a layout.
        ("practicing twice a week, plan to learn guitar in 3 months", "Week 1", "Week 13"),
        ("make me a week-by-week plan to learn spanish in 2 months", "Week 1", "Week 9"),
        ("learn piano in a month", "Week 1", "Week 4"),
        # Review of #2325: past study or experience is not the plan's length.
        ("I have 10 years of experience, make me a 30 day Python plan", "Day 1", "Day 30"),
        ("I studied for 2 months, give me a 30 day plan to learn sql", "Day 1", "Day 30"),
        ("I've been learning for a year, plan the next 3 months of guitar", "Week 1", "Week 13"),
        ("learn spanish in 1.5 months", "Week 1", "Week 7"),
        ("Give me a 30 days of Python plan", "Day 1", "Day 30"),
        ("I had a 30 day Python plan in mind, write it", "Day 1", "Day 30"),
        ("Make a plan for the last 30 days before my exam", "Day 1", "Day 30"),
        ("Give me a Python roadmap: 30 days of lessons", "Day 1", "Day 30"),
        ("with 3 months of spanish behind me, plan the next 6 weeks", "Week 1", "Week 6"),
        ("I studied 5 hours a day last week; plan 10 days of revision", "Day 1", "Day 10"),
        ("make me a study plan, I have 45 days until the exam", "Day 1", "Day 45"),
        ("can you plan 100 days of code for me", "Week 1", "Week 14"),
    ],
)
def test_a_plan_goes_by_the_finest_unit_that_stays_short(text, first, last):
    contract = learning_plan_contract(text)
    unit = first.split()[0]
    assert f"one per {unit.lower()}" in contract
    assert f"{first} | " in contract and contract.split("Required labels, in order: ")[
        1
    ].startswith(first)
    assert f"| {last}." in contract
    assert ("Never list the days inside" in contract) is (unit != "Day")


def test_programming_lesson_contract_uses_named_language_tag():
    contract = programming_lesson_contract("Teach me TypeScript interfaces")
    assert "```typescript" in contract
    assert "inline snippet" in contract
    assert "even when the lesson starts with a concept" in contract
    assert "```quiz" in contract


def test_teach_me_in_70_days_is_a_plan_not_an_interactive_lesson():
    hints = _hints("Teach me Python in 70 days")
    assert LEARNING_PLAN_HINT in hints
    assert TEACHING_HINT not in hints


def test_an_explicit_learning_plan_is_not_crushed_to_short_prose():
    hints = _hints("Give me a 30-day plan to learn FastAPI")
    assert LEARNING_PLAN_HINT in hints
    assert SHORT_RESPONSE_FORMAT_HINT not in hints


# A task asked for step by step is one list of steps, not a plan of weeks or phases.
@pytest.mark.parametrize(
    "query",
    [
        "How to install python step by step",
        "how to make jollof rice step by step",
        "receta de pan paso a paso",
    ],
)
def test_procedure_gets_numbered_steps_not_a_plan(query: str):
    hints = _hints(query)
    assert STEPS_FORMAT_HINT in hints
    assert HOWTO_FORMAT_HINT not in hints
    assert TEACHING_HINT not in hints


# "How to look handsome" got its six tips in the steps card (the owner, 2026-11-27): a plain
# "how to …" is the read's to call one procedure (``steps_turn``), never the words'. The
# prompt leaves its layout open, and gives no card of its own.
@pytest.mark.parametrize(
    "query",
    [
        "How to look handsome",
        "how to save money",
        "how do I set up my new printer",
        "how to tie a tie",
    ],
)
def test_a_plain_how_to_gets_no_card_from_its_words(query: str) -> None:
    hints = _hints(query)
    assert STEPS_FORMAT_HINT not in hints
    assert steps_contract(hints) == []
    assert layout_is_open(query_text=query, is_day_plan=False, minimal_personal_context=False)


def test_walk_me_through_procedure_is_steps_not_an_interactive_lesson():
    hints = _hints("Walk me through changing a tire")
    assert STEPS_FORMAT_HINT in hints
    assert HOWTO_FORMAT_HINT not in hints
    assert TEACHING_HINT not in hints


# A solver owns a worked problem's layout: no week or phase headings beside it.
def test_a_step_by_step_problem_gets_no_plan_layout():
    hints = _hints("explain step by step how to integrate x^2 sin(x)")
    assert HOWTO_FORMAT_HINT not in hints
    assert STEPS_FORMAT_HINT not in hints


def test_brevity_request_is_not_a_lesson():
    hints = _hints("Briefly teach me python dictionaries in one sentence")
    assert TEACHING_HINT not in hints


def test_answer_to_a_lesson_continues_the_lesson():
    hints = _hints("A", lesson=1)
    assert lesson_continue_hint(1) in hints
    assert TEACHING_HINT not in hints


@pytest.mark.parametrize("answer", ["I'm confused", "I have no idea"])
def test_confusion_mid_lesson_is_an_answer_not_a_disclosure(answer):
    hints = _hints(answer, lesson=2)
    assert lesson_continue_hint(2) in hints
    assert PERSONAL_DISCLOSURE_HINT not in hints


def test_new_teach_request_starts_a_new_lesson():
    hints = _hints("Teach me python sets", lesson=3)
    assert TEACHING_HINT in hints
    assert not any("A lesson is in progress" in hint for hint in hints)


def test_full_roadmap_request_exits_an_active_lesson():
    hints = _hints("Give me a 30-day roadmap to learn Python", lesson=3)
    assert LEARNING_PLAN_HINT in hints
    assert not any("A lesson is in progress" in hint for hint in hints)


def test_random_input_mid_lesson_keeps_adaptive_continuation_policy():
    hints = _hints("Bad bdbd head hdjjd jdjdd", lesson=1)
    joined = "\n".join(hints)
    assert "Accidental or unclear input: do not grade it" in joined
    assert "teach Lesson 2" in joined
    assert "Do not repeat Lesson 1" in joined


def test_next_lesson_drops_the_no_headings_rule():
    hints = _hints("B", lesson=2)
    assert lesson_continue_hint(2) in hints
    assert SHORT_RESPONSE_FORMAT_HINT not in hints


def test_short_reply_to_a_lesson_is_not_lightweight():
    # The practice is a quiz card and the reply ends on the preview, not a "?".
    assert is_lightweight_chat_turn("ok", prior_assistant=LESSON_ONE) is False
    assert is_lightweight_chat_turn("thanks", prior_assistant=LESSON_ONE) is True


def _user():
    user = MagicMock()
    user.name = "Bini"
    user.email = "bini@example.com"
    user.location = None
    user.response_tone = None
    user.memory_enabled = True
    user.locale = "en"
    user.timezone = None
    user.custom_instructions = None
    return user


async def _system_prompt(recent, query, memory=""):
    with (
        patch.object(chats_repository, "get_by_id", AsyncMock(return_value=None)),
        patch("app.modules.memory.retrieval.get_memory_block", AsyncMock(return_value=memory)),
        patch("app.modules.todos.build_todos_system_section", AsyncMock(return_value="")),
        patch.object(messages_repository, "list_recent", AsyncMock(return_value=recent)),
    ):
        messages = await build_prompt_messages(
            _user(),
            uuid4(),
            Settings(attachment_rag_enabled=False),
            query_text=query,
            rich_context=bool(memory),
            current_user_message_id=recent[-1].id,
        )
    return system_prompt(messages)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("memory", "demanded"),
    [
        ("", True),
        ("- Learning Python: reached Lesson 3, Dictionaries. Covered: Variables; Lists", False),
        # A course in another subject leaves this one's first lesson as it is.
        ("- Learning Spanish: reached Lesson 2, Greetings. Covered: Sounds", True),
        # Review of #2318: a shared first word is no course ("the", "C" in "vitamin C").
        ("- Learning the Go language: reached Lesson 2, Types. Covered: Values", True),
        ("- Learning Python lists: reached Lesson 2, Slicing. Covered: Indexing", False),
    ],
)
async def test_a_course_in_progress_is_not_asked_for_a_new_lessons_code(memory, demanded):
    """Review of #2318: "teach me python" with Lesson 3 in memory asks where to pick up,
    and the code-and-quiz check once demanded a whole new lesson on top of that."""
    recent = [SimpleNamespace(id=uuid4(), role="user", content="teach me python")]
    system = await _system_prompt(recent, "teach me python", memory=memory)
    assert ("HARD PROGRAMMING-LESSON ACCEPTANCE CHECK" in system) is demanded


@pytest.mark.asyncio
async def test_ok_after_a_lesson_asks_for_the_next_lesson():
    recent = [
        SimpleNamespace(id=uuid4(), role="user", content="Teach me python dictionary step by step"),
        SimpleNamespace(id=uuid4(), role="assistant", content=LESSON_ONE),
        SimpleNamespace(id=uuid4(), role="user", content="ok"),
    ]
    system = await _system_prompt(recent, "ok")
    assert "A lesson is in progress" in system
    assert "teach Lesson 2" in system
    # "ok" would otherwise get the casual one-liner layout.
    assert COMPACT_RESPONSE_FORMAT_HINT not in system


@pytest.mark.asyncio
async def test_random_input_after_a_lesson_does_not_restart_or_regrade_it():
    recent = [
        SimpleNamespace(id=uuid4(), role="user", content="Teach me python dictionary step by step"),
        SimpleNamespace(id=uuid4(), role="assistant", content=LESSON_ONE),
        SimpleNamespace(id=uuid4(), role="user", content="Bad bdbd head hdjjd jdjdd"),
    ]
    system = await _system_prompt(recent, "Bad bdbd head hdjjd jdjdd")
    assert "A lesson is in progress" in system
    assert "Do not repeat Lesson 1" in system
    assert "Accidental or unclear input: do not grade it" in system
    assert "teach Lesson 2" in system


@pytest.mark.asyncio
async def test_ordinary_follow_up_gets_no_lesson_hint():
    recent = [
        SimpleNamespace(id=uuid4(), role="user", content="What is the capital of France?"),
        SimpleNamespace(id=uuid4(), role="assistant", content="Paris."),
        SimpleNamespace(id=uuid4(), role="user", content="And of Spain?"),
    ]
    system = await _system_prompt(recent, "And of Spain?")
    assert "A lesson is in progress" not in system


@pytest.mark.parametrize(
    "text",
    [
        "I want to know american history",
        "I'd like to know more about black holes",
        "I need to understand calculus",
    ],
)
def test_wanting_to_know_a_subject_is_a_lesson(text: str) -> None:
    assert TEACHING_HINT in _hints(text)


@pytest.mark.parametrize(
    "text",
    [
        "I want to know if it will rain tomorrow",
        "I want to know my balance",
        "I want to know the price of gold",
        "I want to know about the new tesla model",
        "I want to know your opinion",
    ],
)
def test_wanting_to_know_a_fact_is_not_a_lesson(text: str) -> None:
    assert TEACHING_HINT not in _hints(text)


@pytest.mark.parametrize(
    "text",
    [
        "help me understand two sum in python",
        "walk me through quicksort",
        "I don't understand recursion",
        "explain merge sort step by step",
    ],
)
def test_understanding_one_idea_is_a_walkthrough_not_a_lesson(text: str) -> None:
    hints = _hints(text)
    assert WALKTHROUGH_HINT in hints
    assert TEACHING_HINT not in hints


@pytest.mark.parametrize("text", ["I don't get it", "help me understand this"])
def test_confusion_without_a_subject_is_not_a_walkthrough(text: str) -> None:
    assert WALKTHROUGH_HINT not in _hints(text)


@pytest.mark.parametrize("hint", [TEACHING_HINT, WALKTHROUGH_HINT])
def test_practice_heading_fits_the_subject_and_the_quiz_fence_stands_alone(hint):
    # "Teach me american history" ended on "Your turn — predict the output" and a
    # ```quiz line with its JSON glued on.
    assert "`### N. Your turn — predict the output`" not in hint
    assert "history: `— check your understanding`" in hint
    assert "```quiz alone on its line and the JSON on the next" in hint


OUTLINE = (
    "Python lets you automate chores and analyse data.\n\n"
    "1. **Variables and types** — store values\n2. **Lists and loops** — work through many\n"
    "3. **Dictionaries** — look things up by name\n\n"
    "New to it, or do you know some already? Pick a number."
)


def test_a_whole_language_gets_its_first_lesson_with_code():
    # "teach me python" is Lesson 1 now, not an outline: its code contract applies.
    assert programming_lesson_contract("teach me python") != ""
    assert programming_lesson_contract("I want to learn python from scratch") != ""


def _turns(*pairs):
    return [SimpleNamespace(role=role, content=content) for role, content in pairs]


def test_outline_awaits_pick_after_a_teach_me_answered_with_an_outline():
    assert outline_awaits_pick(_turns(("user", "teach me python"), ("assistant", OUTLINE)))


@pytest.mark.parametrize(
    "turns",
    [
        # A lesson, not an outline: the lesson goes on instead.
        (("user", "teach me python dictionaries"), ("assistant", LESSON_ONE)),
        # Not a teach-me.
        (("user", "what can python do?"), ("assistant", OUTLINE)),
        # The outline asked nothing.
        (("user", "teach me python"), ("assistant", OUTLINE.replace("?", "."))),
        # An outline further back: the conversation moved on.
        (
            ("user", "teach me python"),
            ("assistant", OUTLINE),
            ("user", "actually, what's the capital of Peru?"),
            ("assistant", "Lima."),
        ),
        (),
    ],
)
def test_outline_awaits_pick_declines(turns):
    assert not outline_awaits_pick(_turns(*turns))


@pytest.mark.parametrize("answer", ["3", "start", "I'm a beginner", "I want to analyse data"])
def test_reply_to_an_outline_teaches_lesson_one(answer):
    hints = _hints(answer, outline_pick=True)
    assert OUTLINE_PICK_HINT in hints
    assert PERSONAL_DISCLOSURE_HINT not in hints
    assert "`### Lesson N: <topic>`" in OUTLINE_PICK_HINT


def test_new_teach_request_after_an_outline_starts_over():
    hints = _hints("teach me cooking", outline_pick=True)
    assert TEACHING_HINT in hints and OUTLINE_PICK_HINT not in hints


@pytest.mark.parametrize("hint", [TEACHING_HINT, WALKTHROUGH_HINT, lesson_continue_hint(2)])
def test_every_lesson_gets_the_shape_for_what_it_teaches(hint: str) -> None:
    """The owner's chat (2026-11-14): atoms and the mole came back as ten `### N. <term>`
    sections, each a Meaning and an Example, the shape built for a language's words; and
    "### 6. Your turn" after five taught items read as a sixth."""
    for shape in (LESSON_WORDS_SHAPE, LESSON_CONCEPT_SHAPE, LESSON_PROCESS_SHAPE, LESSON_PRACTICE):
        assert shape in hint
    assert "### N. Your turn" not in hint


def test_the_turn_after_a_lesson_never_shows_its_card_again() -> None:
    hint = lesson_continue_hint(1)
    assert "never ask whether to go on" in hint
    assert "never show its card again" in hint and "Never work the practice out" in hint


# A task to learn is no lesson: its layout stays open for the read, which decides whether it
# is one practical procedure (``steps_need_corpus.json``); a school method never is (the
# owner, 2026-12-12).
@pytest.mark.parametrize(
    "query",
    [
        "teach me how to balance a chemical equation",
        "teach me how to do long division",
        "teach me how to make a budget",
        "how do I make a budget",
        "how do I do long division",
    ],
)
def test_a_task_to_learn_is_left_to_the_read(query: str) -> None:
    hints = _hints(query)
    assert TEACHING_HINT not in hints
    assert layout_is_open(query_text=query, is_day_plan=False, minimal_personal_context=False)


@pytest.mark.parametrize(
    "query", ["teach me how to solve a quadratic", "teach me photosynthesis", "teach me moles"]
)
def test_a_skill_or_a_topic_to_learn_stays_a_lesson(query: str) -> None:
    hints = _hints(query)
    assert TEACHING_HINT in hints
    assert STEPS_FORMAT_HINT not in hints
    assert not layout_is_open(query_text=query, is_day_plan=False, minimal_personal_context=False)


@pytest.mark.parametrize(
    ("query", "card"),
    [
        ("walk me through balancing a chemical equation", True),
        ("make tea step by step", True),
        # Not asked in words: the read's card, said beside the message (``steps_turn``).
        ("how do I balance a chemical equation", False),
        # A plan, a lesson or a reply to an offer: the card is the how-to's alone (review,
        # 2026-11-14: "yes" to a study plan came back as a dated plan in the card 3 of 3).
        ("yes", False),
        ("teach me photosynthesis", False),
        ("make me a study plan for the week", False),
    ],
)
def test_only_a_how_to_restates_the_steps_card_beside_the_message(query: str, card: bool) -> None:
    assert (steps_contract(_hints(query)) == [STEPS_CONTRACT]) is card
