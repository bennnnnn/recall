"""Two small things the QA chat found (2026-12-11)."""

from __future__ import annotations

from contextvars import copy_context
from types import SimpleNamespace
from typing import cast

import pytest

from app.modules.chat.opener_repeat import opener, repeated_opener_note
from app.modules.chat.prompt.prompt_rules import render_rules
from app.modules.chat.prompt.prompt_sections import CONTEXT_SECTIONS, PromptTurn
from app.modules.chat.turn_trace import begin_turn_trace
from app.services.prompt_safety import MISSING_DETAIL_RULE, wrap_saved_memory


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


def test_saved_memory_never_says_they_never_told() -> None:
    """ "forget where i live" then "what city am i in?" got "You haven't told me"."""
    assert MISSING_DETAIL_RULE in wrap_saved_memory("- User is a nurse")
