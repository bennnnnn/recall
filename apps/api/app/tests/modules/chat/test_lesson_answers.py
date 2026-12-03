"""The contract a lesson's card answer gets (``lesson_answers``): daniel#27's "172.16.8.224?",
graded "Not quite" and followed by Lesson 3 at once (the 500-turn chat, 2026-12-03)."""

from __future__ import annotations

import pytest

from app.modules.chat.lesson.lesson_answers import answer_contract
from app.modules.chat.prompt_constants.lesson_flow import (
    lesson_judge_contract,
    lesson_next_contract,
    lesson_retry_contract,
)
from app.modules.chat.quiz_cards import PracticeCard

_SUBNET = PracticeCard(
    label="Exercise 2",
    question="What is the network address for 172.16.8.200/27?",
    options=("172.16.8.192", "172.16.8.128", "172.16.8.224", "172.16.8.200"),
    answer=0,
)
_WARM_UP = PracticeCard(
    label="Warm-up",
    question="What is the network address for 10.0.5.77 with mask 255.255.255.0?",
    options=("10.0.5.0", "10.0.0.0", "10.0.5.255"),
    answer=0,
)


@pytest.mark.parametrize(
    ("pick", "rule", "contract"),
    [
        ("c", "read.lesson_retry", lesson_retry_contract(2)),
        ("a", "read.lesson_next", lesson_next_contract(2)),
        ("other", "read.lesson_judge", lesson_judge_contract(2)),
    ],
)
def test_a_wrong_pick_tries_again_a_right_one_goes_on(pick: str, rule: str, contract: str) -> None:
    assert answer_contract(2, [(_SUBNET, pick)], [_SUBNET]) == (rule, contract)


def test_only_the_lessons_own_card_counts() -> None:
    # A wrong warm-up on the lesson before re-teaches nothing (review of #2757).
    assert answer_contract(2, [(_WARM_UP, "b")], [_WARM_UP, _SUBNET])[0] == "read.lesson_next"


def test_a_card_whose_key_is_no_option_is_graded_by_nothing() -> None:
    counted_from_one = PracticeCard("Exercise 2", "Which?", ("a", "b", "c", "d"), 4)
    rule, _ = answer_contract(2, [(counted_from_one, "d")], [counted_from_one])
    assert rule == "read.lesson_next"
