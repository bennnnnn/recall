"""Three small things the QA chat found (2026-12-11)."""

from __future__ import annotations

from contextvars import copy_context
from types import SimpleNamespace
from typing import cast

import pytest

from app.modules.chat.everyday_units import in_their_units
from app.modules.chat.opener_repeat import opener, repeated_opener_note
from app.modules.chat.prompt.prompt_rules import render_rules
from app.modules.chat.prompt.prompt_sections import CONTEXT_SECTIONS, PromptTurn
from app.modules.chat.turn_trace import begin_turn_trace
from app.services.prompt_safety import MISSING_DETAIL_RULE, wrap_saved_memory

_CHICAGO = "America/Chicago"


@pytest.mark.parametrize(
    ("reply", "word"),
    [
        ("HAHA okay, one clean compile", "HAHA"),
        ("Haha that is wild", "Haha"),
        ("lol fair", "lol"),
        ("Ugh! mondays", "Ugh"),
        ("🥲 hahaha that hurts", "hahaha"),
        ("I think so", None),
        ("The answer is 5.", None),
        ("Okay, so here's the plan", None),
        ("Hello! What's up?", None),
        ("Hi! What's up?", None),
        ("API keys let you call the service.", None),
        ("NASA launched it in 1977.", None),
        ("HTML is a markup language.", None),
    ],
)
def test_only_a_laugh_or_an_exclamation_is_an_opener_to_name(reply: str, word: str | None) -> None:
    assert opener(reply) == word


def test_the_last_replys_exclamation_is_named_after_the_history() -> None:
    exchange = [
        SimpleNamespace(role="user", content="wow it compiled"),
        SimpleNamespace(role="assistant", content="HAHA okay, genius"),
    ]
    turn = SimpleNamespace(exchange=exchange)
    section = next(rule for rule in CONTEXT_SECTIONS if rule.name == "opener_repeat")

    def render() -> tuple[list[str], list[str]]:
        trace = begin_turn_trace("new")
        built = render_rules([section], cast(PromptTurn, turn), table="context")
        return built, trace.prompt_rules

    built, traced = copy_context().run(render)
    assert built == [repeated_opener_note([("user", "wow"), ("assistant", "HAHA okay")])]
    assert '"HAHA"' in built[0] and traced == ["context.opener_repeat"]


@pytest.mark.parametrize(
    ("reply", "converted"),
    [
        (
            "High near **42°F**. Dew point **-3°C**, visibility **16 km**.",
            "High near **42°F**. Dew point **27°F**, visibility **9.9 miles**.",
        ),
        ("High 40°F. Wind 20 km/h.", "High 40°F. Wind 12 mph."),
        ("High 40°F. Dew point −3°C.", "High 40°F. Dew point 27°F."),
        ("High 60°F. Denver is about 1,600 km away.", "High 60°F. Denver is about 994 miles away."),
    ],
)
def test_a_standalone_reading_is_converted(reply: str, converted: str) -> None:
    assert in_their_units(reply, _CHICAGO, asked="weather?", school=False) == converted


@pytest.mark.parametrize(
    "reply",
    [
        "Nice: 68°F (20°C).",
        "Low 27°F (-3°C).",
        "Bake at 180°C (350°F). Done at 40°F outside.",
        "30°C is 86°F.",
        "High 50°F. Lows 2-5°C overnight.",
        "High 50°F. Between -3 to 5°C at night.",
        "High 50°F. It will be warmer by 5°C.",
        "High 50°F. The 5–10 km trail is muddy.",
        "High 50°F. See `16 km` and [radar](https://x.com/radar/50km).",
        "High 50°F.\n\n```\nvisibility = 16 km\n```",
    ],
)
def test_a_paired_ranged_or_coded_figure_stays(reply: str) -> None:
    assert in_their_units(reply, _CHICAGO, asked="weather?", school=False) == reply


def test_elsewhere_or_asked_in_metric_or_on_school_the_reply_stays() -> None:
    reply = "High near 42°F. Dew point -3°C, visibility 16 km."
    assert in_their_units(reply, "Europe/Berlin", asked="weather?", school=False) == reply
    assert in_their_units(reply, _CHICAGO, asked="weather?", school=True) == reply
    assert in_their_units(reply, _CHICAGO, asked="Paris weather in Celsius?", school=False) == (
        reply
    )
    assert in_their_units("Water boils at 100°C.", _CHICAGO, asked="?", school=False) == (
        "Water boils at 100°C."
    )


def test_saved_memory_never_says_they_never_told() -> None:
    """ "forget where i live" then "what city am i in?" got "You haven't told me"."""
    assert MISSING_DETAIL_RULE in wrap_saved_memory("- User is a nurse")
