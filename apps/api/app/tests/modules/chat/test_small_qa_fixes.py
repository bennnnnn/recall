"""Three small things the QA chat found (2026-12-11)."""

from __future__ import annotations

import pytest

from app.modules.chat.everyday_units import in_their_units
from app.modules.chat.opener_repeat import opener, repeated_opener_note
from app.services.prompt_safety import MISSING_DETAIL_RULE, wrap_saved_memory


@pytest.mark.parametrize(
    ("reply", "word"),
    [
        ("HAHA okay, one clean compile", "HAHA"),
        ("Haha that is wild", "Haha"),
        ("Ugh! mondays", "Ugh"),
        ("🥲 hahaha that hurts", "hahaha"),
        ("I think so", None),
        ("The answer is 5.", None),
        ("Okay, so here's the plan", None),
    ],
)
def test_only_an_exclamation_is_an_opener_to_name(reply: str, word: str | None) -> None:
    assert opener(reply) == word


def test_the_last_replys_exclamation_is_named() -> None:
    pairs = [("user", "wow it compiled"), ("assistant", "HAHA okay, genius")]
    note = repeated_opener_note(pairs)
    assert note is not None and '"HAHA"' in note
    assert repeated_opener_note([("user", "hi"), ("assistant", "Hi! What's up?")]) is None


def test_a_weather_reply_in_fahrenheit_converts_a_pages_celsius() -> None:
    reply = "High near **42°F**. Dew point **-3°C**, visibility **16 km**. Nice: 68°F (20°C)."
    converted = in_their_units(reply, "America/Chicago", school=False)
    assert "**27°F**" in converted and "9.9 miles" in converted
    assert "68°F (20°C)" in converted
    # Elsewhere, on a school question, or with no °F in the reply: as written.
    assert in_their_units(reply, "Europe/Berlin", school=False) == reply
    assert in_their_units(reply, "America/Chicago", school=True) == reply
    assert in_their_units("Water boils at 100°C.", "America/Chicago", school=False) == (
        "Water boils at 100°C."
    )


def test_saved_memory_says_a_missing_detail_is_not_saved() -> None:
    """ "forget where i live" then "what city am i in?" got "You haven't told me"."""
    assert MISSING_DETAIL_RULE in wrap_saved_memory("- User is a nurse")
