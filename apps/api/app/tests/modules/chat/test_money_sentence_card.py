"""A sentence about money in a card is its bold line (the owner's chat, 2026-12-13)."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.money_sentence_card import money_sentence_cards

_REPLY = (
    "**Answer**\n\n```answer\nverified: false\n"
    "About $4.76B per year**, **$396.8M per month, or $13.05M per day.\n```\n\nThat's lit."
)


def test_a_sentence_about_money_leaves_its_card() -> None:
    assert money_sentence_cards(_REPLY) == (
        "**Answer**\n\n**About $4.76B per year, $396.8M per month, or $13.05M per day.**\n"
        "\nThat's lit."
    )


@pytest.mark.parametrize(
    "card",
    [
        "```answer\nverified: true\nx = 4\n```",
        "```answer\nverified: true\n12\\,\\text{cm}^2\n```",
        "```answer\nverified: false\n\\$12.50 per month\n```",
        "```answer\nverified: false\nnot prime\n```",
    ],
)
def test_a_card_of_values_stays(card: str) -> None:
    assert money_sentence_cards(f"**Answer**\n\n{card}\n") == f"**Answer**\n\n{card}\n"
