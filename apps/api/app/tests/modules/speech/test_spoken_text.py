"""A text read aloud loses its emoji and keeps its sentences (``services.spoken.spoken_text``).

``docs/fixtures/spoken_emoji_cases.json`` holds the cases; the phone's
``lib/__tests__/spokenEmoji.test.ts`` holds ``lib/emoji.ts`` to the same ones, so the reply
the phone splits into clips is the text the server reads.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.spoken.spoken_text import without_emoji

FIXTURE = Path(__file__).resolve().parents[6] / "docs" / "fixtures" / "spoken_emoji_cases.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_without_emoji_reads_each_fixture_case(case: dict[str, str]) -> None:
    assert without_emoji(case["text"]) == case["spoken"]


def test_the_fixture_covers_each_kind_the_voice_must_skip_or_keep() -> None:
    ids = " ".join(case["id"] for case in CASES)
    for kind in ("alone", "between words", "flags", "ZWJ", "keycap", "Amharic", "Devanagari"):
        assert kind in ids


@pytest.mark.parametrize("text", ["", "   ", "\n\n", "x" * 5000])
def test_a_text_without_emoji_is_returned_as_is(text: str) -> None:
    assert without_emoji(text) == text


def test_a_long_run_of_emoji_and_spaces_is_one_cut() -> None:
    text = "Start " + "🎉 " * 2000 + "end."
    assert without_emoji(text) == "Start end."
