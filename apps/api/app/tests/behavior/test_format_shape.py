"""The layout judge the format eval uses (``format_shape``), on the owner's example."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.tests.behavior.format_shape import STRUCTURED, misses, shape_of

# The owner's shape for "what are types of science" (2026-11-26), its kinds as bullets and its
# answer's key phrase bold (2026-12-11).
_TARGET = """Science is the study of the world, usually split into **three main groups**.

## Types of Sciences

- **Natural science** — studies the physical and living world.
    - Chemistry
    - Biology
    - Physics
- **Social science** — studies people and societies.
    - History
    - Economics
- **Formal science** — studies abstract systems.
    - Mathematics
    - Logic
"""

# What the app wrote on 2026-11-26: no title, members in a sentence.
_TODAY = """There are three main types of science, with many branches under each.

- 🧪 **Natural sciences**: study the physical world, including physics and chemistry.
- 🧠 **Social sciences**: study human behaviour, including psychology and economics.
- 📐 **Formal sciences**: study abstract systems, including mathematics and logic.
"""


def test_the_owner_s_example_is_the_shape_wanted() -> None:
    assert misses("overview", shape_of(_TARGET)) == []


def test_today_s_reply_lacks_a_title_and_nested_members() -> None:
    assert misses("overview", shape_of(_TODAY)) == [
        "intro not bold",
        "no title",
        "no nested members",
    ]


@pytest.mark.parametrize(
    ("kind", "reply", "lacks"),
    [
        ("fact", "Tokyo is the capital of **Japan**.", []),
        (
            "fact",
            "## Capital\n\nTokyo is the capital of Japan.",
            ["heading on a fact", "fact not bold"],
        ),
        ("casual", "Congrats on the new job! How was your first day?", []),
        ("casual", "Congrats!\n\n- Celebrate\n- Rest", ["list in conversation"]),
        ("maths", "**Given**\n\n```answer\nx = 4\n```", []),
        ("maths", "x is 4.", ["no answer card"]),
        # Numbers only when order matters, and the answer's key phrase bold (owner, 2026-12-11).
        (
            "tips",
            "Sleep comes easier with **a routine**.\n\n## Better Sleep\n\n"
            "1. **Same bedtime** — every night.\n2. **No screens** — an hour before.",
            ["unordered items numbered"],
        ),
        (
            "howto",
            "It takes **two steps**.\n\n## Install Python\n\n"
            "- **Download** — the installer.\n- **Run** — the installer.",
            ["steps not numbered"],
        ),
        ("advice", "Mornings work best: **memory is sharper after sleep**.", []),
        ("advice", "Mornings work best because memory is sharper.", ["intro not bold"]),
        (
            "howto",
            "You need beans and water.\n\n## Making Coffee\n\n```steps\n1. **Grind**\nFine.\n```",
            [],
        ),
        (
            "howto",
            "You need beans and water.\n\n```steps\n1. **Grind**\nFine.\n```",
            ["no title"],
        ),
        (
            "compare",
            "Both are good; **pick by ecosystem**.\n\n## iPhone vs Android\n\n"
            "| | iPhone | Android |\n|---|---|---|\n| Price | High | Any |",
            [],
        ),
        (
            "compare",
            "| | iPhone | Android |\n|---|---|---|\n| Price | High | Any |",
            ["no intro", "no title"],
        ),
    ],
)
def test_each_kind_is_held_to_its_own_shape(kind: str, reply: str, lacks: list[str]) -> None:
    assert misses(kind, shape_of(reply)) == lacks


def test_code_and_card_fences_are_not_read_as_layout() -> None:
    reply = "Here it is.\n\n```python\n# not a heading\n- not a list\n```\n"
    shape = shape_of(reply)
    assert (shape.title, shape.items) == (False, 0)


def test_every_corpus_entry_names_a_known_kind() -> None:
    corpus = json.loads((Path(__file__).parent / "format_corpus.json").read_text())
    kinds = STRUCTURED | {"fact", "casual", "maths", "advice"}
    assert {entry["kind"] for entry in corpus} <= kinds
    assert len({entry["id"] for entry in corpus}) == len(corpus)


def test_a_flag_before_a_bold_name_is_a_bold_name() -> None:
    reply = "Germany entered.\n\n## Chain\n\n- 🇷🇺 **Russia mobilized** — x.\n- 🇩🇪 **Germany** — y."
    assert shape_of(reply).bold_labels == 2
