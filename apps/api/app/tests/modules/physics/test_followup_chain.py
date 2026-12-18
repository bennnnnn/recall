"""A chain of follow-ups to one physics problem, as a student writes them (QA chat,
2026-12-12): "ball dropped from 20m how long to hit the ground", "and how fast", "what if it
was 40m", "draw it". "and how fast" was answered unchecked (its rewrite lost the setup), the
40 m line found no problem behind "and how fast", and "draw it" drew the 20 m drop."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.physics.followup import physics_followup_problem, shown_physics_problem

_DROP = "ball dropped from 20m how long to hit the ground"


def _chat(*lines: str) -> list[Any]:
    messages: list[Any] = []
    for line in lines:
        messages += [
            SimpleNamespace(role="user", content=line),
            SimpleNamespace(role="assistant", content="(answered)"),
        ]
    return messages


@pytest.mark.parametrize(
    "line",
    [
        "how fast",
        "and how fast",
        "how fast does it hit",
        "how fast is it going when it lands",
        "and the speed",
    ],
)
def test_another_quantity_keeps_the_setup_of_the_ask_s_sentence(line: str) -> None:
    assert physics_followup_problem(line, _chat(_DROP)) == "ball dropped from 20m. Find the speed."


def test_a_change_after_a_follow_up_keeps_the_last_ask() -> None:
    assert (
        physics_followup_problem("what if it was 40m", _chat(_DROP, "and how fast"))
        == "ball dropped from 40 m. Find the speed."
    )
    assert (
        physics_followup_problem("and how long", _chat(_DROP, "and how fast", "what if it was 40m"))
        == "ball dropped from 40 m. Find the time."
    )


@pytest.mark.parametrize("referent", [_DROP, "what if it was 40m"])
def test_draw_it_shows_the_problem_as_last_changed(referent: str) -> None:
    recent = _chat(_DROP, "and how fast", "what if it was 40m")
    assert (
        shown_physics_problem("draw it", referent, asked=True, recent=recent)
        == "ball dropped from 40 m. Find the speed. draw it"
    )


def test_draw_it_with_no_follow_up_shows_the_problem_itself() -> None:
    recent = _chat(_DROP, "thanks")
    assert shown_physics_problem("draw it", _DROP, asked=True, recent=recent) == f"{_DROP}. draw it"


def test_a_follow_up_worded_as_a_problem_is_replayed_and_a_long_chain_followed() -> None:
    """Review of #3040: "what if it was dropped from 40 m" is replayed, never a new start, and
    four follow-ups still draw the last change."""
    assert (
        physics_followup_problem("and how fast", _chat(_DROP, "what if it was dropped from 40 m"))
        == "ball dropped from 40 m. Find the speed."
    )
    recent = _chat(
        _DROP, "and how fast", "what if it was 40m", "and how long", "what if it was 60m"
    )
    assert shown_physics_problem("draw it", _DROP, asked=True, recent=recent) == (
        "ball dropped from 60 m. Find the time. draw it"
    )
