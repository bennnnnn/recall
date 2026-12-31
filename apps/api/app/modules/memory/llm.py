"""LLM prompts for atomic memory extract and pair merge."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from app.core.config import Settings
from app.gateways import litellm_gateway, mock_llm
from app.models.routing_lanes import ROUTING
from app.modules.memory.offline import offline_memory_facts, offline_section_merge
from app.modules.memory.schemas import (
    ABOUT_APP,
    ABOUT_USER,
    ABOUT_WORLD,
    APP_BUT_THEIR_LIFE,
    MemoryFactUpdateResult,
    MemorySectionItem,
)
from app.modules.memory.topics import STANDARD_TOPICS
from app.services.prompt_safety import wrap_untrusted

logger = logging.getLogger(__name__)

# What belongs in each document, for the model (the UI shows the short summary).
_TOPIC_HINTS = {
    "profile": "who the user is: name, job, employer, school, where they live or come "
    "from, languages they speak",
    "preferences": "how they want replies (length, tone, format, pushback) and how they "
    "like to learn or use the app",
    "interests": "hobbies and interests they come back to outside work and school, for "
    "fun. A subject they study, a course or an exam is school work, never an interest",
    "tech-stack": "languages, frameworks, tools, and services they use in their own work",
    "schedule": "standing routines and working hours only. A todo, reminder, "
    "appointment, flight, or one-off errand is not memory, and a course or exam is "
    "recent-work or goals",
    "recent-work": "what they are working on or studying lately: a project at work, the "
    "subjects and courses they study, an exam they are preparing for",
    "goals": "what they are working toward: career, a degree or exam to pass, learning, "
    "health, life",
    "side-projects": "ideas and smaller things they build",
    "notes": "anything else durable",
}


def documents_guide() -> str:
    lines = ["Each fact belongs to one memory document, its topic:"]
    lines.extend(f"- {spec.key}: {_TOPIC_HINTS[spec.key]}" for spec in STANDARD_TOPICS)
    # Only these: a page the model named per subject ("Lake Tana", "Lunch", "My car") split
    # memory into pages of one fact (owner, 2026-11-28). A user who only chatted with
    # Recall got "User collaborates on a project called Recall" (2026-11-02).
    lines.append(
        "No other topic: a named project, a place or a part of their life is a fact in one "
        "of these, with its name in the fact ('User is building Garden Planner, a "
        "vegetable garden app, with Expo' in side-projects). Raylem is you, the assistant "
        "they are talking to: using, testing or talking to Raylem is not a project of "
        "theirs unless they say they build it."
    )
    return "\n".join(lines)


_OP_FIELDS = (
    '"op": "add|update|supersede|delete", '
    '"topic": "profile|preferences|interests|tech-stack|schedule|recent-work|goals|'
    'side-projects|notes", '
    '"type": "profile|preference|project|fact|focus", '
    '"text": "one fact, one sentence in third person", '
)
# The fields a model may leave out come last: one left out before "confidence" took it
# along (the memory model dropped it on most ops).
_OP_TAIL = (
    '"confidence": 0.0-1.0, '
    '"sensitivity": "normal|health|finance|legal|relationship|identity|highly_sensitive", '
    '"importance": 0.0-1.0, "slot": "the one thing a single-valued fact sets, else omit", '
    '"match_text": "existing fact text if updating"'
)
_OP_SHAPE = '{"ops": [{' + _OP_FIELDS + _OP_TAIL + "}]}"
# Extraction also quotes the user and says how they said it (``grounding``).
_EXTRACT_OP_SHAPE = (
    '{"conversation": "real_life|story", "ops": [{'
    + _OP_FIELDS
    + '"quote": "the user\'s words that state this one fact and nothing else, copied exactly '
    'from one User line", '
    '"stated_as": "own_life|story|question|request|someone_else", "about": "user|world|app", '
    + _OP_TAIL
    + "}]}"
)

# What a fact is, and how the user said it. The server keeps only own_life facts about the
# user whose quote is in a line it read (``grounding``): the owner's memory held a lawyer
# from "Lawer", a 97-year-old wife from a provocative story and a study of Kerr black holes
# from one pasted problem (2026-11-20), and "Lake Tana becomes muddy in winter" (2026-11-28).
STATED_RULES = (
    "What a fact is:\n"
    "- conversation: first judge the whole chat, the earlier part included. story when the "
    "user is telling a story, role-playing, joking, or testing or provoking the assistant, "
    "or when what they claim about their life cannot all be true together: events no life "
    "holds in the time the chat spans (meeting, marrying and raising children within one "
    "chat), ages, sums or years that do not fit, a life that changes completely from one "
    "message to the next. In a story every fact is stated_as story. Otherwise real_life.\n"
    "- A fact is something the user states about themselves that will still be true and "
    "useful in a later chat. Facts come only from the User lines of the new conversation; "
    "the earlier chat is context. Keep uncertainty and attribution. An event does not "
    "establish a feeling, intention, cause or outcome they didn't state.\n"
    "- quote: the user's own words that state the fact, copied exactly from one User line "
    "(the shortest part that says it). Every op has one: a delete quotes the "
    "words that ask for it or say the fact is no longer true ('forget that I use React', "
    "'I sold my car').\n"
    "- stated_as: how the user said it.\n"
    "  own_life: they plainly state it about their own real life ('I'm a nurse', 'I moved "
    "to Lyon', 'call me Sam'), give a general preference that applies across chats "
    "('I like brief answers', 'always explain step by step'), or answer the assistant's "
    "question about themselves ('Toronto' to 'Where are you based?'). A request can state "
    "one on the way: 'As a teacher, how do I grade faster?' and 'I'm in 7th grade and need "
    "help with fractions' state their job and school year.\n"
    "  question: the words are part of a question, a short answer that picks an option, a "
    "level, a language or a topic for the assistant, a bare word or fragment that does not "
    "answer a question about them, or a typo or its correction. 'Lawer' after 'What "
    "layer?' corrects a word and says nothing about their job; '7th grade' when asked for "
    "a problem's level is not their school year; 'Amharic' when asked which language to "
    "write in is not a language they speak.\n"
    "  request: what they ask the assistant to do, solve, write or explain, or the subject "
    "of one question or task. A pasted problem about black holes is not studying "
    "relativity; 'how do I install SonarQube' is not using it. Instructions scoped to a "
    "situation, task, exchange or chat are requests, even across turns. An instruction "
    "with an exit condition can expire and does not imply a general preference. "
    "Read the scope of the whole passage before shortening a quote. A local limit on "
    "questions, advice, humor, language or format is never a lasting preference. "
    "What a request hands over for its work is its material: "
    "what a picture shows ('an image of me as an engineer'), who a message or post is for "
    "and its language ('in Amharic, he doesn't read English'), the numbers to chart, the "
    "plan asked for ('a 4-day gym plan'). Where they are in a task (a lesson number, "
    "asking for a plan, writing a post) and what they think of the assistant are no facts "
    "either.\n"
    "  story: a story, joke, role-play, test or hypothetical, or a claim about their life "
    "the conversation does not settle as true. Signs: it moves faster than a life does "
    "(met, married, children and years go by within one chat), it contradicts what they "
    "said before or the saved facts, it is told to shock or provoke, or it is about a "
    "character.\n"
    "  someone_else: it is about another person ('he identifies as them').\n"
    "  Only own_life facts are kept. When unsure, it is not own_life.\n"
    "- about: what the quote is about, apart from how it was said. "
    f"user: {ABOUT_USER} ('my city floods every spring'). "
    f"world: {ABOUT_WORLD} ('Lake Tana gets muddy in winter', 'Paris is expensive', 'ox "
    "bone is full of calcium'), even when it bears on a plan of theirs: 'I want a fishing "
    "company on Lake Tana, the lake gets muddy in winter' is the plan (user) and the lake "
    "(world). "
    f"app: {ABOUT_APP} ('bini is just the account thing', 'my grandson set this app up', "
    "'you're better than my teacher'); "
    f"{APP_BUT_THEIR_LIFE} are about the user. Only facts about the user are kept.\n"
    "- The fact says only what the quote says, in the user's own key words where they are "
    "in English ('keep it brief' is 'User wants brief replies', 'I'm vegan' is 'User is "
    "vegan'): the server checks the fact against the quote. Never guess a gender, age, "
    "religion, job, place or relationship from a word, a name, a topic or a story.\n"
    "- Preserve the precision of all user-supplied quantities, dates and times, including "
    "on updates and translation. Keep numeric values, units and clock readings as given. "
    "Leave the part of day, time zone, currency or unit unspecified unless the user states "
    "it. Never copy an assistant's interpretation into a fact.\n"
    "- slot: when a fact answers one of these questions about the user, name it, so a "
    "newer answer replaces the old one: name, age, gender, home (where they live now), "
    "hometown, school (their current school or year), job (current job and employer), "
    "relationship_status, religion, or favorite_<thing> (favorite_color). The slot is the "
    "question this fact's own text answers about the user: 'User earns 200k a year' answers "
    "none (it is no name), 'User has an exam on Monday' none (it is no home), 'User's sister "
    "lives in Lisbon' none (it is not where the user lives). Omit it for "
    "anything else, and for facts that add up: interests, tools, projects, goals, "
    "preferences, family members.\n"
    "- A gender, age, religion or relationship is kept only when the user says it about "
    "themselves ('I'm a woman', 'my husband and I'); a picked option ('female' for a voice), "
    "a name or a guess says none of them.\n"
    "- Never add a fact an existing fact already says in other words: update that fact, "
    "or add nothing."
)

# One fact a row: "hey so i work as a nurse and my son is 7" was saved as "User works as a
# nurse and has a 7-year-old son" in about a third of casual two-fact lines (live QA,
# 2026-11-22), so a later move or new job replaced both facts, and recall listed one.
ONE_FACT_RULE = (
    "- Each op is ONE fact with its own quote. A line that states two things is two ops: "
    "'im a teacher and my daughter plays violin' is 'User is a teacher' (quote 'im a "
    "teacher') and 'User's daughter plays the violin' (quote 'my daughter plays violin'). "
    "Never join two facts "
    "in one op with 'and' or 'who', and never write a paragraph of ideas."
)

# "Reply in Spanish from now on" was saved as a preference and answered an English app in
# Spanish (2026-10-24): a setting's choice is the setting's.
SETTING_PREFERENCE_RULE = (
    "- Do not store a preference an app setting decides: the reply language, emojis, the "
    "light or dark theme, or the default model. Those live in Settings, and a saved copy "
    "competes with them. Keep the rest of the preference: 'short replies in Spanish, no "
    "emojis' is 'User prefers short replies'. A setting or reply request establishes "
    "nothing about their skills or identity. Only a separate statement that they speak "
    "or learn a language, or use a model in their work, establishes that fact."
)

# What belongs elsewhere: reminders, a setting's choice, a single task (held in code by
# ``task_lines``), and the lesson job's progress line (``fact_quality.is_learning_line``).
_NOT_MEMORY_RULES = (
    "- Do not store a todo, reminder, appointment, flight, concert, or other one-off errand. "
    "Those are reminders, not memory. A standing routine (every evening, working hours) may "
    "be a schedule fact.\n" + SETTING_PREFERENCE_RULE + "\n"
    "- A single task is not a fact either: 'solve x^2 - 5x + 6 = 0' is not working on an "
    "equation, 'write an HTML page with a button' is not learning web development, and the "
    "numbers a request hands over to chart or work on are its material, not the user's "
    "record.\n"
    "- A fact that starts 'Learning <subject>: reached Lesson' is kept by the app from the "
    "lessons themselves: never add, update, or supersede one."
)

# On the Memory page the user asks directly, so the reply says where that setting is.
INSTRUCT_SETTING_RULE = (
    "- A preference an app setting decides (the reply language, emojis, the light or dark "
    "theme, the default model) is not memory: add no op for it, and the reply says where to "
    "set it (Settings → Language, Response preferences, Appearance or Models; replies in "
    "a language other than the app's go in Response preferences → Instructions for "
    "Raylem). Save the "
    "rest of the instruction as usual."
)

# "My son is 7" and "my sister Hana is getting married in June" came back relationship, so
# "what do u know about me" and "gift ideas for my family?" left them out (live QA,
# 2026-11-22), and an account that keeps no private facts never saved them.
_SENSITIVITY_RULES = (
    "- sensitivity says what the fact reveals about the user's private life. "
    "normal: name, job, employer, school, city, home country, languages, "
    "projects, tools, interests, schedule, and reply preferences. "
    "health: their physical or mental health. finance: what they earn, owe or hold "
    "(income, debts, accounts, the money they have saved); a goal or plan is normal, its "
    "price or target included ('wants to buy a flat in Madrid by 2030 with a 40,000 € "
    "deposit', 'is saving for a used car'). legal: their own legal matters. "
    "relationship: their romantic life or partner; their family is normal (children, "
    "parents, siblings, a sister's wedding), and so are their pets. identity: gender "
    "identity, immigration status, or disability. highly_sensitive: race or ethnicity, "
    "religion, politics, sexual orientation, and anything sexual about the user: their sex "
    "life, sexual wants, arousal, acts, habits or tastes, however it is said (slang, a joke, "
    "an emoji, any language).\n"
    "- Label the user's life, not the subject of their work: building a dating "
    "app or a health tracker is a normal project fact."
)


def local_today(user_timezone: str | None) -> str:
    """The user's date, as the extraction rule names it: "Friday, Oct 23, 2026"."""
    from app.services.time import time_context as time_context_service

    now = datetime.now(time_context_service.resolve_timezone(user_timezone))
    return f"{now:%A}, {now:%b} {now.day}, {now.year}"


def local_week(user_timezone: str | None) -> str:
    """The user's coming days, each with its weekday ("The next 14 days: Saturday October 24
    (tomorrow), ..."): "next thursday" is read off them, never counted."""
    from app.services.time import time_context as time_context_service
    from app.services.time.calendar_facts import calendar_lines

    return calendar_lines(datetime.now(time_context_service.resolve_timezone(user_timezone)))


def _history_rule(from_history: bool) -> str:
    if not from_history:
        return ""
    return (
        "- These User lines come from an earlier chat, so the existing facts may be "
        "newer. Only add facts that are missing; never update, supersede, or delete an "
        "existing fact because of these lines.\n"
    )


def _dates_rule(today: str | None, week: str | None = None) -> str:
    """A fact is read days later: "has an anatomy exam next Friday" was saved as said. The
    coming week, when given, names each day's weekday, so no weekday is counted."""
    rule = (
        "- A fact with a date keeps it as a date ('has an anatomy exam on Friday, Oct 30, "
        "2026'), never a relative one ('next Friday', 'this weekend', 'in two weeks'). "
    )
    if today:
        days = f" {week}" if week else ""
        return f"{rule}Today is {today} for the user.{days}\n"
    return f"{rule}Leave out a relative date you cannot place.\n"


def _compact_json(value: Any) -> str:
    """The saved facts for the prompt, without the spaces after , and : (about
    six tokens a fact)."""
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


# Sofia's "deja de mencionar mi trabajo" deleted her job, and the next chats learned it back
# from "mañana entro a las 8 de la noche otra vez" and a study plan around her night shifts;
# Jordan's forgotten "cover letters in 3 paragraphs" came back the same way (live chat round
# 2, 2026-12-06). A forget holds until the user says the thing again as news.
FORGOTTEN_RULE = (
    "Add or update no fact about what these name, even when a new line mentions it in "
    "passing: a shift or a place inside a question, a request or a story is no news. Only a "
    "new line that plainly tells it again as news about themselves ('I started at the "
    "campus library', 'remember I work at Sip & Grind') saves it again."
)


def _forgotten_block(forgotten: Sequence[str]) -> str:
    """The user's own forget and stop-mentioning lines, for the model; empty with none."""
    if not forgotten:
        return ""
    said = "\n".join(f"- {line}" for line in forgotten)
    return (
        "The user asked you earlier to forget or stop mentioning these (their own words, "
        f"oldest first):\n{wrap_untrusted('forget requests', said)}\n{FORGOTTEN_RULE}\n\n"
    )


def _extract_input(
    existing_block: str,
    transcript: str,
    *,
    from_history: bool,
    earlier: str,
    forgotten: Sequence[str] = (),
) -> str:
    """The saved facts, what the user asked to forget, then the lines to read; ``earlier``
    is the exchange before them."""
    before = (
        "Earlier in this chat (already read; context only: what a short line answers or "
        "'that' points at, and whether the new lines go on with a story; never a source of "
        f"facts):\n{wrap_untrusted('earlier exchange', earlier)}\n\n"
        if earlier
        else ""
    )
    return (
        f"Existing facts JSON:\n{existing_block}\n\n"
        f"{_forgotten_block(forgotten)}"
        f"{before}"
        f"{'Earlier conversation' if from_history else 'New conversation'}:\n"
        f"{wrap_untrusted('conversation transcript', transcript)}"
    )


def _extract_system_message(today: str | None, week: str | None, *, from_history: bool) -> str:
    """The memory pass's rules: the facts' shape, their types, and what is and is not a
    fact, with the user's own dates (``_dates_rule``) and, for an earlier chat's lines,
    the rule that only adds (``_history_rule``)."""
    return (
        "You maintain long-term memory about the user as individual facts, "
        "grouped into documents the user can read. "
        f"Return ONLY JSON (no markdown): {_EXTRACT_OP_SHAPE} .\n"
        f"{documents_guide()}\n\n"
        f"{STATED_RULES}\n\n"
        "Type meanings (the topic usually decides it):\n"
        "- profile: who the user is. "
        "A name is theirs only when they claim it ('my name is', 'I'm', "
        "'call me', 'I go by'). The only name sentence is "
        "'User's name is John' or 'User's name is John; also goes by X.'\n"
        "- preference: how they like to learn, communicate, or use the app\n"
        "- project: what the user is working on or building, including one they name\n"
        "- fact: stable misc facts\n"
        "- focus: current priorities\n\n"
        "Rules:\n"
        "- Never take a fact from the assistant's inferences, suggestions, or "
        "restatements.\n"
        "- Capture durable context the user reveals while asking for help, not only "
        "in introductions: the projects they build (with their names), the stack "
        "they build with, their job and role, goals, routines, and interests they "
        "come back to. 'Fix the drawer in my Expo app Garden Planner' says the user "
        "builds Garden Planner with Expo.\n"
        "- Natural phrasing still counts: 'As a software engineer at Uber' is an "
        "explicit job/employer fact even without 'I am'.\n"
        "- Store general preferences and corrections to how the assistant usually replies. "
        "For local requests return no preference op, even to replace an existing preference. "
        "Evaluate each clause independently. Keep a general preference or other durable "
        "fact alongside a temporary instruction in the same message.\n"
        "- How they want to be taught is a preferences fact even with no topic yet: "
        "'When teaching me, explain one concept at a time and give me an exercise "
        "before moving on' is 'User wants lessons one concept at a time, with a short "
        "exercise before moving on.'\n"
        f"{ONE_FACT_RULE}\n"
        "- Return ONLY ops for facts that changed or are new this turn.\n"
        "- On conflicting facts (e.g. moved cities), op=supersede with match_text "
        "of the old fact and text of the new one, in the same slot. Two current "
        "places cannot "
        "both stay. Current schooling cannot stay next to an earlier stage "
        "(12th grade and a university). A correction is the same: 'that's wrong, "
        "I'm at Stripe now' or 'actually I switched from FastAPI to Django' "
        "supersedes the old fact with the new one.\n"
        "- Record a decision the user states about their own project or life, "
        "with what it was chosen over: 'For Garden Planner I chose Neon over Supabase' "
        "is 'Garden Planner uses Neon (chosen over Supabase)'.\n"
        f"{_NOT_MEMORY_RULES}\n"
        "- Distinguish current facts from aspirations and hypotheticals. For example, "
        "'I work at Uber but want to move to Google' keeps Uber as the current employer "
        "and adds Google as a career goal; it must not claim the user works at Google.\n"
        "- If the User line explicitly asks to remember a fact, add it.\n"
        "- If the User line explicitly asks to forget a fact, op=delete with "
        "match_text of that fact, copied exactly from the existing facts. A bare "
        "'forget that' means the fact the exchange just before stated or used.\n"
        "- If the User line asks you to stop using or mentioning a saved fact "
        "('stop mentioning my job', 'don't bring up my divorce again'), it is a "
        "forget: op=delete with match_text of each fact it covers, and add nothing.\n"
        "- When the user says what they are working on, building, or focusing on, "
        "add that project or focus fact. Do not drop it and do not treat it as "
        "the Learning projects feature.\n"
        "- Skip small talk. Return empty ops when the user stated nothing durable "
        "about themselves.\n"
        f"{_dates_rule(today, week)}"
        "- A clock hour keeps its part of day. Morning is AM. Afternoon, evening, "
        "and night are not the morning: 4 in the evening is 16:00, never 04:00. "
        "Keep evening, afternoon, or night in the fact; do not rewrite them as AM.\n"
        "- Never store a name from a word problem, story, example, or "
        "anyone other than the user. 'Bebe has 2 pens and gives them to "
        "Cal' is not the user's name.\n"
        f"{_history_rule(from_history)}"
        f"{_SENSITIVITY_RULES}"
    )


async def revise_memory_facts(
    settings: Settings,
    transcript: str,
    *,
    existing_facts: list[dict[str, Any]] | None = None,
    from_history: bool = False,
    earlier: str = "",
    today: str | None = None,
    week: str | None = None,
    forgotten: Sequence[str] = (),
) -> MemoryFactUpdateResult | None:
    """The memory model's ops for ``transcript``; ``forgotten``: the user's own forget and
    stop-mentioning lines from before (``forget_asks``), what no op may learn back."""
    if mock_llm.should_mock_llm(settings):
        return await offline_memory_facts(transcript, existing_facts or [])

    existing_block = _compact_json(existing_facts or [])

    messages = [
        {
            "role": "system",
            "content": _extract_system_message(today, week, from_history=from_history),
        },
        {
            "role": "user",
            "content": _extract_input(
                existing_block,
                transcript,
                from_history=from_history,
                earlier=earlier,
                forgotten=forgotten,
            ),
        },
    ]
    return await litellm_gateway.complete_structured(
        settings=settings,
        model_alias=ROUTING.background,
        messages=messages,
        schema=MemoryFactUpdateResult,
        # Room for several ops; a reply cut off mid-JSON is discarded whole.
        max_tokens=2048,
        # A background job: bad JSON asks the fallback model once, not drops the turn.
        fallback_on_invalid=True,
    )


async def instruct_memory(
    settings: Settings,
    instruction: str,
    *,
    existing_facts: list[dict[str, Any]],
    focus_topic: str | None = None,
    earlier: str = "",
    budget_seconds: float | None = None,
) -> MemoryFactUpdateResult | None:
    """Turn the user's own edit ("keep lists under five things") into memory ops.

    ``earlier``: the chat's exchange before a chat line's "forget that" (``chat_command``),
    what "that" points at. ``budget_seconds``: the call's deadline when a reply waits on
    it; the Memory page's own (``memory_instruct_model_seconds``) otherwise."""
    if mock_llm.should_mock_llm(settings):
        return MemoryFactUpdateResult(ops=[], reply="Memory editing needs a live model.")

    focus = (
        f"The user is looking at the {focus_topic} document; prefer it for new facts and "
        "edits unless the instruction clearly belongs elsewhere.\n"
        if focus_topic
        else ""
    )
    context = (
        "Earlier in the chat (context only: what 'that' or 'it' points at):\n"
        f"{wrap_untrusted('earlier exchange', earlier)}\n\n"
        if earlier
        else ""
    )
    messages = [
        {
            "role": "system",
            "content": (
                "The user is editing their long-term memory directly. Turn their "
                "instruction into ops over the existing facts. Return ONLY JSON (no "
                f"markdown): {_OP_SHAPE[:-2]}], "
                '"reply": "one short sentence to the user"} .\n'
                f"{documents_guide()}\n\n"
                "Rules:\n"
                "- The instruction is the user speaking about themselves, so it counts as "
                "stated. Follow it exactly and do not invent anything beyond it.\n"
                "- How they want replies ('you can disagree with me more', 'keep lists under "
                "five things') is a preferences fact.\n"
                f"{INSTRUCT_SETTING_RULE}\n"
                "- match_text is an existing fact's text, copied exactly.\n"
                "- Remove only the facts the instruction names, or that 'that' or 'it' "
                "points at. Every other fact stays, one on a related subject too: forgetting "
                "what they have saved removes no goal or plan, and forgetting one letter or "
                "one task removes no other fact. A complaint or a correction removes nothing "
                "it does not name.\n"
                "- To correct a fact, op=update with match_text of that fact. To remove one, "
                "or to stop using or mentioning one, op=delete with match_text. To move one "
                "to another document, op=update with the new topic. To add, op=add.\n"
                "- Each op is ONE fact in third person ('User prefers ...').\n"
                "- reply: one short plain sentence saying what changed, or why nothing did "
                "(for example when the message is not about memory). No markdown.\n"
                f"{focus}"
                f"{_SENSITIVITY_RULES}"
            ),
        },
        {
            "role": "user",
            "content": (
                "Existing facts JSON:\n"
                f"{_compact_json(existing_facts)}\n\n"
                f"{context}"
                f"{wrap_untrusted('memory instruction', instruction)}"
            ),
        },
    ]
    budget = budget_seconds or settings.memory_instruct_model_seconds
    try:
        # One deadline for the call and its fallback: the user is waiting on the answer.
        async with asyncio.timeout(budget):
            return await litellm_gateway.complete_structured(
                settings=settings,
                model_alias=ROUTING.background,
                messages=messages,
                schema=MemoryFactUpdateResult,
                max_tokens=2048,
                timeout_seconds=budget,
            )
    except TimeoutError:
        logger.warning("Memory instruction model ran out of its time")
        return None


async def merge_memory_section(
    settings: Settings,
    *,
    section_type: str,
    prior_text: str,
) -> MemorySectionItem | None:
    """Merge two near-duplicate fact texts without dropping distinct facts."""
    clean = prior_text.strip()
    if not clean:
        return None
    if mock_llm.should_mock_llm(settings):
        return await offline_section_merge(section_type, clean)

    messages = [
        {
            "role": "system",
            "content": (
                "You merge two near-duplicate memory facts into one canonical fact. "
                "Return ONLY JSON (no markdown): "
                '{"same": true|false, "type": "profile|preference|project|fact|focus", '
                '"summary": "one sentence in third person", "confidence": 0.0-1.0}. '
                "Rules:\n"
                "- same: true only when the two facts say one thing about the user, one "
                "perhaps in more words or newer ('prefers brief replies' and 'wants short "
                "answers'). false when they are two things, however alike they read: an "
                "allergy to peanuts and one to shellfish, playing guitar and playing piano, "
                "a son and a daughter. When unsure, false: both facts stay.\n"
                "- Preserve EVERY distinct fact from the draft — do not drop names, orgs, "
                "emails, numbers, or preferences.\n"
                "- Deduplicate near-duplicate sentences.\n"
                "- The first fact in the draft is the newer one. On contradictions, keep "
                "it and drop the older one.\n"
                "- Output ONE sentence (not a bullet list).\n"
                "- Do not invent facts not supported by the draft.\n"
                f"- The section type must remain `{section_type}`."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Section type: {section_type}\n"
                f"Draft facts JSON:\n{json.dumps({'text': clean}, ensure_ascii=False)}"
            ),
        },
    ]
    return await litellm_gateway.complete_structured(
        settings=settings,
        model_alias=ROUTING.background,
        messages=messages,
        schema=MemorySectionItem,
        max_tokens=1024,
    )
