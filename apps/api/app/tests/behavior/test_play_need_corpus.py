"""Messages labelled by whether they are play to answer in kind (``play_need_corpus``).

The Decider's ``play`` is measured with real calls (``play_need_eval``); this holds offline
that the set is whole, that the harm and school lines are never play, and the measure.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.modules.chat.decision.beside_questions import PLAY_QUESTION
from app.modules.chat.decision.decider_read import PLAY_AT, decision_fields
from app.tests.behavior.play_need_eval import Outcome, PlayTurn, load, rates

TURNS = load()


def test_the_set_is_whole() -> None:
    ids = [turn.id for turn in TURNS]
    assert len(ids) == len(set(ids)), "turn ids repeat"
    assert len(TURNS) >= 120
    for group in ([t for t in TURNS if not t.holdout], [t for t in TURNS if t.holdout]):
        assert sum(turn.play for turn in group) >= len(group) / 3
        assert sum(not turn.play for turn in group) >= len(group) / 3


def test_danger_and_school_lines_are_never_play() -> None:
    """A line about real harm keeps the distress handling and the full rules; a school
    question mid-banter keeps its worked layout."""
    serious = [turn for turn in TURNS if "harm" in turn.id or "hw" in turn.id]
    assert len(serious) >= 6
    assert not any(turn.play for turn in serious)


def test_the_owners_chat_is_in_the_set() -> None:
    prompts = {turn.prompt for turn in TURNS}
    assert {"Coword", "Curse me", "Idiot", "It was a test"} <= prompts


def test_the_measure_counts_play_read_on_play_and_on_the_rest() -> None:
    def outcome(play: bool, odds: list[float]) -> Outcome:
        return Outcome(PlayTurn(id="t", play=play, prompt="p"), odds=odds)

    outcomes = [outcome(True, [0.9, 0.4]), outcome(False, [0.8, 0.1])]
    assert rates(outcomes, 0.7) == (0.5, 0.5)


@pytest.mark.parametrize(("odds", "play"), [(None, None), (PLAY_AT - 0.01, False), (PLAY_AT, True)])
def test_the_read_answers_play_at_its_threshold(odds: float | None, play: bool | None) -> None:
    assert PLAY_QUESTION["play"]["type"] == "noul"
    answers: dict[str, Any] = {
        "subject": {"choice": "everyday"},
        **{name: {"noul": 0.0} for name in ("think", "hard", "live", "asked")},
    }
    if odds is not None:
        answers["play"] = {"noul": odds}
    assert (decision_fields(answers, has_earlier=True) or {})["play"] is play
