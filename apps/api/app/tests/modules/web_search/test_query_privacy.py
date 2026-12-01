"""A web search sends what the conversation says, never what saved memory knows about
the user (pre-launch review): the query leaves the server for an outside service."""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.web_search.query_privacy import without_saved_facts
from app.services.prompt_safety import saved_memory_facts, wrap_saved_memory
from app.tests.tool_context import tool_context

_FACTS = (
    "User is allergic to peanuts",
    "User lives in Denver",
    "User's son Abel is 7",
    "User works as a nurse at St. Mary's hospital",
    "User builds apps with React Native",
)


@pytest.mark.parametrize(
    ("said", "query", "sent"),
    [
        # Saved facts the chat never named are taken out.
        ("good snacks for a hike?", "peanut-free hiking snacks Denver", "free hiking snacks"),
        (
            "fun weekend activities for kids",
            "activities for 7 year old Abel",
            "activities for 7 year old",
        ),
        ("night shift tips", "night shift tips for nurses", "night shift tips for"),
        # What the user wrote stays, saved or not.
        ("weather in Denver tomorrow", "Denver weather tomorrow", "Denver weather tomorrow"),
        (
            "is React Native still worth it?",
            "React Native worth it 2026",
            "React Native worth it 2026",
        ),
        (
            "peanut allergy and flying rules",
            "peanut allergy airline rules",
            "peanut allergy airline rules",
        ),
        # A fact's abbreviation or plain word is no fact of theirs (measured: an address's
        # "St" and "live" weather were taken out).
        ("dukem directions", "Dukem 1114 U St NW", "Dukem 1114 U St NW"),
        ("is it raining in Nairobi", "Nairobi weather live", "Nairobi weather live"),
        # Nothing saved in the query: unchanged.
        ("who won the world cup", "world cup winner", "world cup winner"),
    ],
)
def test_a_query_keeps_only_what_the_conversation_says(said, query, sent):
    assert without_saved_facts(query, _FACTS, [said]) == sent


def test_a_query_of_saved_facts_alone_becomes_the_users_own_line():
    assert without_saved_facts("Abel nurse Denver", _FACTS, ["what should we do today?"]) == (
        "what should we do today?"
    )


def test_an_earlier_line_of_the_chat_counts_as_said():
    said = ["what about snacks for him?", "my son Abel starts school soon"]
    assert without_saved_facts("snacks for Abel school", _FACTS, said) == "snacks for Abel school"


def test_no_saved_facts_leaves_the_query_alone():
    assert without_saved_facts("peanut-free snacks", (), ["snacks?"]) == "peanut-free snacks"


def test_the_prompts_saved_facts_are_read_back_without_their_notes():
    block = (
        "Known facts about the user:\n\n## Facts\n"
        "- User is allergic to peanuts (said 2026-11, private)\n"
        "- User lives in Denver (said 2026-10)\n"
        "- User may like jazz (said 2026-09, unconfirmed)"
    )
    messages = [
        {"role": "system", "content": "rules"},
        {"role": "system", "content": wrap_saved_memory(block)},
        {"role": "user", "content": "- not a fact"},
    ]
    assert saved_memory_facts(messages) == (
        "User is allergic to peanuts",
        "User lives in Denver",
        "User may like jazz",
    )
    assert saved_memory_facts([{"role": "system", "content": "no memory here"}]) == ()


@pytest.mark.asyncio
async def test_the_search_tool_sends_no_saved_fact():
    from app.modules.web_search.tool import WebSearchAdapter

    ctx = replace(
        tool_context(user_query="good snacks for a hike?"),
        saved_facts=_FACTS,
        user_texts=("good snacks for a hike?",),
    )
    run_search = AsyncMock(return_value=([], []))
    with patch("app.modules.web_search.tool.run_cached_search", run_search):
        await WebSearchAdapter(Settings()).invoke(
            {"query": "peanut-free hiking snacks Denver"}, ctx
        )
    assert run_search.await_args is not None
    assert run_search.await_args.args[1] == ["free hiking snacks"]


def test_the_tool_tells_the_model_to_keep_saved_facts_out():
    from app.modules.web_search.tool import WebSearchAdapter

    assert (
        "Never put what saved memory says about the user" in WebSearchAdapter(Settings()).describe()
    )


@pytest.mark.asyncio
async def test_the_phones_own_location_stays_in_the_query():
    # The city came from the phone, not memory, though a saved fact names it too.
    from app.modules.web_search.tool import WebSearchAdapter

    ctx = replace(
        tool_context(user_query="any good concerts this weekend?"),
        saved_facts=_FACTS,
        user_texts=("any good concerts this weekend?",),
        user_location="Denver, Colorado",
    )
    run_search = AsyncMock(return_value=([], []))
    with patch("app.modules.web_search.tool.run_cached_search", run_search):
        await WebSearchAdapter(Settings()).invoke({"query": "concerts this weekend Denver"}, ctx)
    assert run_search.await_args is not None
    assert any("Denver" in query for query in run_search.await_args.args[1])
