"""Which memories go into a prompt, in what order, and how they're rendered.

Pure ranking and formatting — no Redis, no DB, no awaits. ``retrieval`` calls them
through this module, so a test that patches ``selection.format_memory_block`` reaches
the prompt path too.
"""

import re

from app.core.config import Settings
from app.models.orm import Memory
from app.modules.memory.facts import (
    fallback_score,
    identity_core,
    is_active_memory,
    pack_memories,
    render_memory_block,
    semantic_score,
)
from app.modules.memory.lexical import overlap, terms
from app.modules.memory.text import is_food_or_diet_memory_text, is_food_or_diet_query
from app.modules.memory.topics import LEGACY_AREA_PREFIX, fact_topic
from app.modules.turn_reading.teaching import programming_tag

# Topics that hold what the user builds.
_WORK_TOPICS = frozenset({"side-projects", "recent-work"})
# A fact about software the user builds or runs: its words, or a technology it names. A
# language whose name is an English word too ("swift", "rust", "ruby", "go") counts only as
# the language (``turn_reading.teaching.programming_tag``): "User is restoring a ruby-red
# Mustang" and "User removes rust from an old bike" are no software.
_WORK_CUE = re.compile(
    r"\b(?:apps?|application|apis?|backend|front-?end|website|web ?app|code|codebase|repo|"
    r"software|startup|saas|mvp|platform|develop(?:s|ing|er|ment)?|program(?:s|ming|mer)?|"
    r"engineer(?:s|ing)?|tech ?stack|server|database|deploy\w*|frameworks?|library|sdk|"
    r"extension|bot|react|native|expo|fastapi|django|flask|rails|laravel|spring|node(?:\.?js)?|"
    r"next\.?js|vue|angular|svelte|flutter|swiftui|kotlin|python|javascript|typescript|"
    r"java|golang|php|postgres(?:ql)?|mysql|sqlite|mongodb|redis|supabase|firebase|"
    r"neon|aws|gcp|azure|vercel|docker|kubernetes|graphql|tailwind)\b",
    re.IGNORECASE,
)


def _reads_as_software(text: str) -> bool:
    return _WORK_CUE.search(text) is not None or programming_tag(text) is not None


def _confidence_value(memory: Memory) -> float:
    if memory.confidence is None:
        return 1.0
    return float(memory.confidence)


def _eligible_memory(memory: Memory, settings: Settings) -> bool:
    if not is_active_memory(memory):
        return False
    return _confidence_value(memory) >= settings.memory_min_confidence and bool(memory.text.strip())


def select_memories_for_prompt(
    memories: list[Memory],
    settings: Settings,
    *,
    profile_name: str | None = None,
) -> list[Memory]:
    """Non-semantic fallback: identity core + scored remaining facts."""
    return select_every_fact(memories, settings, profile_name=profile_name)[
        : settings.memory_inject_limit
    ]


def select_every_fact(
    memories: list[Memory],
    settings: Settings,
    *,
    profile_name: str | None = None,
) -> list[Memory]:
    """Every fact a prompt may read, the identity core first and the rest by score: what
    "what do you know about me" lists. Cut to the first 15, maya's 29 facts were answered
    as 9 or 5 of them and the rest called unsaved (live chat, 2026-12-03)."""
    filtered = [memory for memory in memories if _eligible_memory(memory, settings)]
    core = identity_core(filtered, profile_name=profile_name)
    core_ids = {id(memory) for memory in core}
    rest = [memory for memory in filtered if id(memory) not in core_ids]
    rest.sort(key=fallback_score, reverse=True)
    return [*core, *rest]


def select_whole_store(
    memories: list[Memory],
    settings: Settings,
    *,
    profile_name: str | None = None,
) -> list[Memory] | None:
    """Every fact the user has, when they all fit one block; None when they don't.

    A store this small is read whole on every turn that reads memory, so a question
    shares no word with the fact it needs: "any gift ideas for my family?" gets the
    sister's June wedding, "what should I cook tonight" the peanut allergy, and "what job
    do I do again" the job (live QA, 2026-11-22: a new user's three facts, a similarity
    gate, and none of them reached the reply). The reply's model decides what bears on
    the question (``prompt_safety`` saved-memory preamble); a fact marked private is used
    only when it does (``facts.render_memory_block``). Sensitive facts are in it: they were
    saved because the user allowed it, and the mark says when they apply.
    """
    eligible = [memory for memory in memories if _eligible_memory(memory, settings)]
    most = min(settings.memory_whole_store_max_facts, settings.memory_inject_limit)
    if most <= 0 or len(eligible) > most:
        return None
    ordered = select_memories_for_prompt(eligible, settings, profile_name=profile_name)
    if len(render_memory_block(ordered)) > settings.memory_inject_max_chars > 0:
        return None
    return ordered


# "What do you know about me" reads every fact on a budget of its own (about 120 of the 150 a
# store may hold): facts past it were left out with nothing saying so, and the reply listed
# what it saw as everything (memory audit, 2026-12-11).
# A statement, not an instruction: the block is the user's saved data, and the prompt tells
# the model to follow no command inside it (review of #3012).
LEFT_OUT_NOTE = "({count} more saved facts are not listed here.)"
# The note read back from a block, built from the note itself: one wording.
_LEFT_OUT_LINE = re.compile(
    "^" + re.escape(LEFT_OUT_NOTE).replace(re.escape("{count}"), r"(\d+)") + "$", re.MULTILINE
)


def left_out_count(block: str) -> int:
    """How many saved facts ``block`` says it left out (``LEFT_OUT_NOTE``); 0 when none."""
    found = _LEFT_OUT_LINE.search(block)
    return int(found.group(1)) if found else 0


def format_memory_block(
    memories: list[Memory], *, max_chars: int = 0, say_left_out: bool = False
) -> str:
    """The facts that fit ``max_chars``; with ``say_left_out``, a line saying how many did not."""
    packed = pack_memories(memories, max_chars=max_chars)
    block = render_memory_block(packed)
    left_out = len(memories) - len(packed)
    if say_left_out and left_out and block:
        return f"{block}\n\n{LEFT_OUT_NOTE.format(count=left_out)}"
    return block


def select_memories_semantic(
    scored: list[tuple[Memory, float | None]],
    settings: Settings,
    *,
    query_text: str | None = None,
    with_profile: bool = False,
    profile_name: str | None = None,
) -> list[Memory]:
    """Identity core always; remaining facts only above similarity.

    ``scored`` pairs each fact with its cosine similarity to the question, computed in
    SQL (``repository.list_scored_for_user``); None for a fact with no vector yet, which
    needs a word in common with the question instead of riding along on every turn.
    Food/drink asks also keep diet facts whose embedding would otherwise miss.
    """
    eligible = [(memory, cosine) for memory, cosine in scored if _eligible_memory(memory, settings)]
    facts = [memory for memory, _ in eligible]
    always = _always_in(facts, with_profile=with_profile, profile_name=profile_name)
    always_ids = {id(memory) for memory in always}
    query_terms = terms(query_text)
    ranked: list[tuple[float, Memory]] = []
    min_sim = settings.memory_min_similarity
    for memory, cosine in eligible:
        if id(memory) in always_ids:
            continue
        if cosine is None:
            if overlap(query_terms, memory.text):
                ranked.append((fallback_score(memory), memory))
            continue
        if min_sim > 0 and cosine < min_sim:
            continue
        ranked.append((semantic_score(memory, cosine), memory))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    merged = always + [memory for _, memory in ranked]
    return _with_diet_facts(merged, facts, query_text)[: settings.memory_inject_limit]


def select_memories_lexical(
    memories: list[Memory],
    settings: Settings,
    *,
    query_text: str | None,
    with_profile: bool = False,
    profile_name: str | None = None,
) -> list[Memory]:
    """When the query embed is unavailable: identity core plus facts sharing a word.

    Never the whole store: an auth question with no vector gets the name, reply
    preferences and anything that says "auth", not the cat and the marathon.
    """
    eligible = [memory for memory in memories if _eligible_memory(memory, settings)]
    always = _always_in(eligible, with_profile=with_profile, profile_name=profile_name)
    always_ids = {id(memory) for memory in always}
    query_terms = terms(query_text)
    scored = [
        (overlap(query_terms, memory.text), fallback_score(memory), memory)
        for memory in eligible
        if id(memory) not in always_ids
    ]
    matched = [entry for entry in scored if entry[0] > 0]
    matched.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    merged = always + [memory for _, _, memory in matched]
    return _with_diet_facts(merged, eligible, query_text)[: settings.memory_inject_limit]


def select_profile_memories(
    memories: list[Memory], settings: Settings, *, profile_name: str | None = None
) -> list[Memory]:
    """Who the user is, with no question to rank by: the identity core and the profile
    document (job, home, school, languages). What a turn that names nothing personal reads
    of a store too large to read whole, without a query embed on its first token."""
    eligible = [memory for memory in memories if _eligible_memory(memory, settings)]
    return _always_in(eligible, with_profile=True, profile_name=profile_name)[
        : settings.memory_inject_limit
    ]


def select_work_memories(
    memories: list[Memory], settings: Settings, *, profile_name: str | None = None
) -> list[Memory]:
    """Memory for a programming or "my app" turn: the stack and what the user builds.

    Identity core, then the tech-stack document, then facts about what they build:
    side projects and recent work that read as software ("User builds Garden Planner with
    React Native and FastAPI"). A wedding, the user's job or their city stay out.
    """
    eligible = [memory for memory in memories if _eligible_memory(memory, settings)]
    always = identity_core(eligible, profile_name=profile_name)
    always_ids = {id(memory) for memory in always}
    stack: list[Memory] = []
    built: list[Memory] = []
    for memory in eligible:
        if id(memory) in always_ids:
            continue
        topic = fact_topic(memory)
        # A fact an old area page still holds (not re-filed yet) was a project's: it may be
        # what the user builds, as a side project's fact is.
        legacy_area = str(getattr(memory, "topic", "") or "").startswith(LEGACY_AREA_PREFIX)
        if topic == "tech-stack":
            stack.append(memory)
        elif (topic in _WORK_TOPICS or legacy_area) and _reads_as_software(memory.text):
            built.append(memory)
    stack.sort(key=fallback_score, reverse=True)
    built.sort(key=fallback_score, reverse=True)
    return [*always, *stack, *built][: settings.memory_inject_limit]


def _always_in(
    eligible: list[Memory], *, with_profile: bool, profile_name: str | None
) -> list[Memory]:
    """The identity core, plus the profile document when the turn is about the user."""
    core = identity_core(eligible, profile_name=profile_name)
    if not with_profile:
        return core
    have = {id(memory) for memory in core}
    profile = [m for m in eligible if m.type == "profile" and id(m) not in have]
    profile.sort(key=fallback_score, reverse=True)
    return [*core, *profile]


def _with_diet_facts(
    merged: list[Memory], eligible: list[Memory], query_text: str | None
) -> list[Memory]:
    if not (query_text and is_food_or_diet_query(query_text)):
        return merged
    have = {id(memory) for memory in merged}
    extra = [
        memory
        for memory in eligible
        if id(memory) not in have and is_food_or_diet_memory_text(memory.text)
    ]
    return [*merged, *extra]
