"""The opening of a reply in plain words, as the answer-ready push shows it."""

from __future__ import annotations

import pytest

from app.modules.notifications.reply_opening import reply_opening


@pytest.mark.parametrize(
    "reply, opening",
    [
        ("## Lisbon\n\n**Yes**, the night train runs daily.", "Yes, the night train runs daily."),
        (
            "Use `sorted()`:\n\n```python\nsorted(xs)\n```\n\nIt returns a list.",
            "Use sorted(): It returns a list.",
        ),
        ("| a | b |\n|---|---|\n| 1 | 2 |\n\nThe table shows it.", "The table shows it."),
        ("See [the docs](https://example.com) 🎉.", "See the docs."),
        ("The answer is $x^2 + 1$.", "The answer is x^2 + 1."),
        ("", ""),
        ("```python\nprint(1)\n```", ""),
    ],
)
def test_the_opening_is_plain_words(reply, opening):
    assert reply_opening(reply, min_chars=120) == opening


def test_the_opening_stops_once_long_enough():
    reply = " ".join(f"Sentence number {n} is here." for n in range(2_000))
    opening = reply_opening(reply, min_chars=60)
    assert 60 <= len(opening) < 120
    assert opening.startswith("Sentence number 0 is here.")


def test_a_reply_that_opens_on_a_long_code_block_has_no_opening():
    reply = "```\n" + "x = 1\n" * 2_000 + "```\nDone."
    assert reply_opening(reply, min_chars=120) == ""
