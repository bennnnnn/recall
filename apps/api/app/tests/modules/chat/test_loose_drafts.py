"""No paragraph bold from end to end; a prose request's piece in its card."""

from __future__ import annotations

import pytest

from app.modules.chat.loose_drafts import in_a_card, settle_loose_draft, without_bold_paragraphs

_PIECE = (
    "Opponents argue that social media harms teens by feeding anxiety and comparison. They "
    "believe edited photos and likes make teens feel they are never enough. While these "
    "concerns are valid, the harm comes from how it is used, and teens who set limits keep "
    "the good parts without the worst of it."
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
        # A question back, and a refusal: no piece.
        "What topic should the essay be on? And how long should it be?",
        "I can't write that essay for you. It would break your school's rules.",
        # A remark first or last that is no lead or question: the edges are not clear.
        f"Sure! Here's a body paragraph about connection.\n\n{_PIECE}",
        f"{_PIECE}\n\nLet me know if you'd like it more formal.",
    ],
)
def test_no_piece_or_unclear_edges_get_no_card(reply: str) -> None:
    assert in_a_card(reply) == reply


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
