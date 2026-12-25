"""A sentence about money in a card is its bold line (the owner's chat, 2026-12-13)."""

from __future__ import annotations

from typing import cast

import pytest

from app.modules.chat.finalize.finalize_passes import FinalizeState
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
        # TeX is maths written out (review of #3041).
        "```answer\nverified: false\n\\text{Total cost} = $800\n```",
        "```answer\nverified: false\n$1{,}250 \\text{ per month}\n```",
        # Inline maths, and a checked card, keep their card (review of #3041, round 2).
        "```answer\nverified: false\nThe speed is $20$ meters per second\n```",
        "```answer\nverified: false\nBoth $3$ and $-2$ satisfy the equation.\n```",
        "```answer\nverified: false\n$5$ hours and $30$ minutes\n```",
        "```answer\nverified: true\nAbout $4.76B per year in all\n```",
    ],
)
def test_a_card_of_values_stays(card: str) -> None:
    assert money_sentence_cards(f"**Answer**\n\n{card}\n") == f"**Answer**\n\n{card}\n"


def test_a_card_of_one_amount_a_line_keeps_them_apart() -> None:
    reply = "```answer\nverified: false\n$1,250 per month\n$15,000 per year\n```\n"
    assert money_sentence_cards(reply) == "**$1,250 per month; $15,000 per year**\n"


def test_a_sentence_in_any_script_leaves_its_card() -> None:
    reply = "```answer\nverified: false\nВы будете получать $4.76B в год и $396.8M в месяц.\n```\n"
    assert money_sentence_cards(reply) == (
        "**Вы будете получать $4.76B в год и $396.8M в месяц.**\n"
    )


def test_the_practice_offer_survives_the_cards_bold_line() -> None:
    """The offer reads the card, so it runs first; the card then becomes its line, and the
    offer stays after it (review of #3041)."""
    from types import SimpleNamespace

    from app.modules.chat.practice_offer import offer_practice
    from app.modules.chat.practice_offer_line import OFFERS

    ctx = SimpleNamespace(
        instant_reply=_REPLY,
        verified_subject=object(),
        user=SimpleNamespace(locale="en", custom_instructions=None),
        user_message_content="what if we make 10b every 2.1 years",
        worked_language=None,
        recent_messages=[],
        live_read=None,
    )
    state = SimpleNamespace(
        ctx=ctx, text=_REPLY, cut_off=False, user_stopped=False, open_questions=()
    )
    offered = offer_practice(cast(FinalizeState, state))
    assert OFFERS["en"] in offered
    final = money_sentence_cards(offered)
    assert "```answer" not in final
    assert final.rstrip().endswith(OFFERS["en"])
