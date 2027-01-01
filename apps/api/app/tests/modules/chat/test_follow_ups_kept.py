"""Good questions the filter dropped, and requests that got none (2026-10-29 probe).

Under "How do I change a flat tire?" the model wrote "How do I jack up the car?" and
"Do I need to torque the nuts?"; under "how tall is mount everest" it wrote "why does
everest grow taller". All were dropped, and with fewer than three kept, none showed.
"pros and cons of working remotely" and "Make me a weekly workout plan" never asked.
"""

from __future__ import annotations

import pytest

from app.modules.chat.related.related_questions import (
    accepted_questions,
    general_question,
)


def test_a_question_on_a_nearby_topic_needs_no_word_of_the_reply() -> None:
    candidates = [
        "How do I jack up the car?",
        "How to check tire pressure",
        "What to keep in a car emergency kit",
    ]
    kept = accepted_questions("How do I change a flat tire?", candidates)
    assert kept == [candidates[0], candidates[1] + "?", candidates[2] + "?"]


@pytest.mark.parametrize(
    ("candidate", "kept"),
    [
        ("why does everest grow taller", "Why does everest grow taller?"),
        ("How tall is Everest in miles.", "How tall is Everest in miles?"),
        # A topic needs no mark (owner, 2027-01-01).
        ("The highest mountains in Africa", "The highest mountains in Africa"),
    ],
)
def test_a_question_without_its_mark_is_kept_as_a_question(candidate: str, kept: str) -> None:
    question = "how tall is mount everest"
    assert accepted_questions(question, [candidate]) == [kept]


_LONG_ANSWER = "A considered answer with several parts. " * 12


@pytest.mark.parametrize(
    ("request_text", "asks"),
    [
        ("pros and cons of working remotely", True),
        ("Make me a weekly workout plan, I can go 4 days a week", True),
        ("Plan a 3 day trip to Rome for me", True),
        ("Create a monthly budget for 4000 a month", True),
        # A draft is the user's to send: no follow-ups under it.
        ("Write a short email to my landlord about a leaking sink", False),
        ("make me a reminder to call mom at 5", False),
    ],
)
def test_a_request_to_know_gets_follow_ups(request_text: str, asks: bool) -> None:
    assert general_question(request_text, _LONG_ANSWER) is asks
