"""No paragraph bold from end to end; a prose request's piece in its card."""

from __future__ import annotations

import pytest

from app.modules.chat.loose_drafts import in_a_card, settle_loose_draft, without_bold_paragraphs

_PIECE = (
    "Opponents argue that social media harms teens. They believe comparison hurts. "
    "While these concerns are valid, the problem is how it is used."
)
_BOLD = f"**{_PIECE}**"


def test_a_bold_paragraph_is_set_plain() -> None:
    reply = f"Here's a paragraph for your side:\n\n{_BOLD}\n\nWant a conclusion too?"
    assert without_bold_paragraphs(reply) == (
        f"Here's a paragraph for your side:\n\n{_PIECE}\n\nWant a conclusion too?"
    )


@pytest.mark.parametrize(
    "kept",
    [
        "**Social media does more good than harm for teens.**",
        'You could end with: **"Therefore, teach teens to use it well. It works."**',
        "- **Hook.** Start broad. Then narrow it down.",
        "> **A quote. In bold.**",
        "**Given**  \n$m = 25$ g. **Required** n.",
        "Most adults need **7 to 9 hours of sleep**. Teens need more.",
        f"```copy\n{_BOLD}\n```",
    ],
)
def test_a_line_a_list_item_a_quote_and_a_card_keep_their_bold(kept: str) -> None:
    assert without_bold_paragraphs(kept) == kept


def test_a_prose_requests_loose_piece_goes_in_a_card() -> None:
    reply = f"Here's one for your side:\n\n{_BOLD}\n\nWant a conclusion too?"
    assert settle_loose_draft(reply, "can u give me a counterargument paragraph") == (
        f"Here's one for your side:\n\n```copy\n{_PIECE}\n```\n\nWant a conclusion too?"
    )
    # The whole reply is the piece: all of it in the card.
    assert in_a_card(f"{_PIECE}\n\n{_PIECE}") == f"```copy\n{_PIECE}\n\n{_PIECE}\n```"


@pytest.mark.parametrize(
    "reply",
    [
        f"```copy\n{_PIECE}\n```",
        f"## Intro\n\n{_PIECE}",
        f"- {_PIECE}",
        "Sure: one line only.",
    ],
)
def test_a_carded_laid_out_or_one_line_reply_stays(reply: str) -> None:
    assert in_a_card(reply) == reply


def test_only_a_prose_request_gets_the_card() -> None:
    assert settle_loose_draft(_PIECE, "what do critics say about social media?") == _PIECE
