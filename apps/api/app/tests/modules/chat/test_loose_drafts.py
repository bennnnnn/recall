"""No paragraph bold from end to end: plain, or on a prose request the piece's card."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.chat.finalize.finalize_passes import FINALIZE_PASSES
from app.modules.chat.loose_drafts import (
    draft_in_its_card,
    emails_in_their_card,
    plain_copy_cards,
    settle_loose_draft,
    without_bold_paragraphs,
)

_PIECE = (
    "Opponents argue that social media harms teens by feeding anxiety and comparison. They "
    "believe edited photos and likes make teens feel they are never enough. While these "
    "concerns are *valid*, the harm comes from how it is used."
)
_PLAIN = _PIECE.replace("*valid*", "valid")
_BOLD = f"**{_PIECE}**"
_ASK = "give me a counterargument paragraph for my side"


def test_a_bold_paragraph_is_set_plain() -> None:
    reply = f"Here's a paragraph for your side:\n\n{_BOLD}\n\nWant a conclusion too?"
    assert without_bold_paragraphs(reply) == (
        f"Here's a paragraph for your side:\n\n{_PIECE}\n\nWant a conclusion too?"
    )


def test_on_a_prose_request_it_is_the_pieces_card_as_text() -> None:
    reply = f"Here's one for your side:\n\n{_BOLD}\n\nWant a conclusion too?"
    assert settle_loose_draft(reply, _ASK) == (
        f"Here's one for your side:\n\n```copy\n{_PLAIN}\n```\n\nWant a conclusion too?"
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
        # A plain paragraph is never carded: its edges are no edge to trust.
        _PIECE,
    ],
)
def test_a_line_a_list_item_a_quote_and_plain_text_stay(kept: str) -> None:
    assert settle_loose_draft(kept, _ASK) == kept


def test_a_piece_the_model_carded_in_bold_is_plain_text_in_its_card() -> None:
    assert settle_loose_draft(f"```copy\n{_BOLD}\n```", _ASK) == f"```copy\n{_PLAIN}\n```"


@pytest.mark.parametrize(
    "body",
    [
        # A question back that ends on a statement.
        "I'd love to help with that intro. To write a strong one, I need to know your topic. "
        "Once you tell me the topic, I'll draft an intro with a hook and a clear thesis.",
        # A refusal, a curly apostrophe and "sorry" first.
        "I'm sorry, but I can\u2019t write your whole essay for you. But I can help you plan it.",
    ],
)
def test_a_bold_question_back_or_refusal_is_set_plain_not_carded(body: str) -> None:
    assert settle_loose_draft(f"**{body}**", _ASK) == body


def test_a_bold_tip_after_the_card_only_loses_its_bold() -> None:
    reply = f"```copy\n{_PLAIN}\n```\n\n**Tip: end on your thesis. It says where you are going.**"
    assert settle_loose_draft(reply, _ASK) == (
        f"```copy\n{_PLAIN}\n```\n\nTip: end on your thesis. It says where you are going."
    )


@pytest.mark.parametrize(
    "thesis",
    [
        "**The U.S. should ban TikTok for teens under sixteen.**",
        "**Dr. King changed America forever.**",
    ],
)
def test_an_abbreviation_or_a_title_ends_no_sentence(thesis: str) -> None:
    assert settle_loose_draft(thesis, _ASK) == thesis


@pytest.mark.parametrize(
    "closer",
    [
        "**Want me to make it more formal? Or add a hook?**",
        "**Tip: Read it aloud before you submit. It helps you catch errors.**",
    ],
)
def test_a_bold_closer_after_a_plain_piece_only_loses_its_bold(closer: str) -> None:
    reply = f"{_PIECE}\n\n{closer}"
    assert settle_loose_draft(reply, _ASK) == f"{_PIECE}\n\n{closer.strip('*')}"


def test_a_bold_piece_in_a_list_item_only_loses_its_bold() -> None:
    reply = "1. Intro:\n\n   **Social media is everywhere. Teens use it every single day.**"
    assert settle_loose_draft(reply, _ASK) == (
        "1. Intro:\n\n   Social media is everywhere. Teens use it every single day."
    )


def test_only_a_prose_request_gets_the_card() -> None:
    assert settle_loose_draft(_BOLD, "what do critics say about social media?") == _PIECE


def _ctx(asked: str, **fields: Any) -> SimpleNamespace:
    turn: dict[str, Any] = {"writes_piece": False, "live_read": None, "recent_messages": []}
    return SimpleNamespace(user_message_content=asked, **{**turn, **fields})


def test_the_finalize_pass_puts_the_piece_in_its_card() -> None:
    """The pass is wired to the turn's message."""
    loose = next(each for each in FINALIZE_PASSES if each.name == "loose_draft")
    state = SimpleNamespace(text=_BOLD, ctx=_ctx(_ASK))
    assert loose.run(state) == f"```copy\n{_PLAIN}\n```"  # type: ignore[arg-type]  # a state's two fields


def test_the_finalize_pass_reads_the_turns_writing_mark() -> None:
    """The read's word, for an ask the word list misses ("a thesis on dogs")."""
    loose = next(each for each in FINALIZE_PASSES if each.name == "loose_draft")
    for writes, expected in ((True, f"```copy\n{_PLAIN}\n```"), (False, _PIECE)):
        ctx = _ctx("a thesis on dogs", writes_piece=writes)
        assert loose.run(SimpleNamespace(text=_BOLD, ctx=ctx)) == expected  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_a_read_that_asks_for_no_writing_leaves_the_cards_marks() -> None:
    """The word list calls "how to write a poem" prose; the model carded its explanation."""
    loose = next(each for each in FINALIZE_PASSES if each.name == "loose_draft")
    reply = "```copy\n## Rhyme\n\nPick **pairs**.\n```"
    asked = "write me an essay on poems"
    for writes, expected in ((False, reply), (None, "```copy\nRhyme\n\nPick pairs.\n```")):
        read = asyncio.get_running_loop().create_future()
        read.set_result(SimpleNamespace(writes=writes, follow=None))
        state = SimpleNamespace(text=reply, ctx=_ctx(asked, live_read=read))
        assert loose.run(state) == expected  # type: ignore[arg-type]


def test_a_change_to_a_text_in_markdown_keeps_its_marks() -> None:
    loose = next(each for each in FINALIZE_PASSES if each.name == "loose_draft")
    reply = "```copy\n## Setup\n\nRun **it**.\n```"
    asked = "write a shorter essay from it"
    for before, expected in (
        ("write a README in markdown", reply),
        ("write an essay on dogs", "```copy\nSetup\n\nRun it.\n```"),
    ):
        said = [SimpleNamespace(role="user", content=before)]
        state = SimpleNamespace(text=reply, ctx=_ctx(asked, recent_messages=said))
        assert loose.run(state) == expected  # type: ignore[arg-type]


def test_the_longest_paragraph_is_the_whole_replys_and_one_card_at_most() -> None:
    """A tip after a fence is still shorter than the piece before it (review of #3019)."""
    tip = "**Tip: read it aloud. It helps you hear the rhythm.**"
    reply = f"{_PIECE}\n\n```mermaid\ngraph TD; A-->B\n```\n\n{tip}"
    assert settle_loose_draft(reply, _ASK) == reply.replace(tip, tip.strip("*"))


def test_a_reply_with_any_draft_card_gets_no_second_one() -> None:
    reply = f"```sms\nSee you at 6!\n```\n\n{_BOLD}"
    assert settle_loose_draft(reply, _ASK) == f"```sms\nSee you at 6!\n```\n\n{_PIECE}"


@pytest.mark.parametrize("between", ["\n\n", "\n\n```mermaid\ngraph TD; A-->B\n```\n\n"])
def test_two_equal_bold_pieces_get_one_card(between: str) -> None:
    first = "Teens use phones a lot every day. Schools should teach them balance now."
    second = "Parents can set limits at home too. Families should talk about it often."
    reply = f"**{first}**{between}**{second}**"
    assert settle_loose_draft(reply, _ASK) == f"```copy\n{first}\n```{between}{second}"


def test_a_title_after_a_blank_line_loses_its_mark() -> None:
    """The phone draws a card holding a heading as the reply's own text, with no Copy."""
    assert plain_copy_cards("```copy\n\n# Dogs\nLoyal.\n```") == "```copy\n\nDogs\nLoyal.\n```"
    sections = "```copy\n# Dogs\n\n# Introduction\nLoyal.\n\n# Введение\nДа.\n```"
    assert "#" not in plain_copy_cards(sections)
    count = "```copy\n# of guests: 40\n```"
    assert plain_copy_cards(count) == count


@pytest.mark.parametrize(
    ("text", "carded"),
    [
        ("Here:\n\n```\nSubject: Hi\n\nBody\n```", "Here:\n\n```email\nSubject: Hi\n\nBody\n```"),
        ("```\nObjet : Panne\n\nBonjour\n```", "```email\nObjet : Panne\n\nBonjour\n```"),
        ("~~~\nТема: Интернет\n~~~", "~~~email\nТема: Интернет\n~~~"),
        (
            "```\nTo: support@example.com\nSubject: Heater\n\nHi\n```",
            "```email\nTo: support@example.com\nSubject: Heater\n\nHi\n```",
        ),
        ("```\nCourse: 101\nSubject: maths\n```", None),
        ("```\nsubject = 1\n```", None),
        ("```yaml\nSubject: maths\n```", None),
        ("```\nSubject: Hi\n\nHello", "```email\nSubject: Hi\n\nHello"),
    ],
)
def test_an_email_fenced_without_its_label_gets_its_card(text, carded):
    assert emails_in_their_card(text) == (carded or text)


@pytest.mark.parametrize(
    ("asked", "writes", "text", "carded"),
    [
        ("write a cover letter for a barista job", None, "```\nDear Sir\n```", "copy"),
        ("text my friend that i will be late", None, "Here:\n```\nRunning late\n```", "message"),
        ("write an instagram caption for my photo", None, "```\nSalt air\n```", "social"),
        ("write an email to my landlord", None, "```\nTo: a@b.co\n\nHi\n```", "email"),
        ("escribe una carta a mi jefe", True, "```\nHola\n```", "copy"),
        ("write a cover letter", None, "```copy\nDear Sir\n```\n```\nx\n```", None),
        ("write a cover letter", None, "```\na\n```\n```\nb\n```", None),
        ("write a python script that says hi", None, "```\nprint('hi')\n```", None),
        ("draw ascii art of a cat", None, "```\n=^.^=\n```", None),
        ("what does this error message for my router mean?", False, "```\nNXDOMAIN\n```", None),
        ("convert this text to binary: hi", False, "```\n01101000\n```", None),
        (
            "correct this: I has a dog",
            True,
            "Original:\n```\nI has a dog\n```\nCorrected:\n```\nI have a dog\n```",
            None,
        ),
    ],
)
def test_a_draft_in_a_box_with_no_label_gets_its_requests_card(asked, writes, text, carded):
    expected = text.replace("```", f"```{carded}", 1) if carded else text
    assert draft_in_its_card(text, asked, writes=writes) == expected


def test_every_header_the_phone_reads_makes_the_card():
    fixture = Path(__file__).parents[6] / "docs/fixtures/email_header_labels.json"
    labels = json.loads(fixture.read_text())
    for label in labels["subject"]:
        assert emails_in_their_card(f"```\n{label}: x\n```") == f"```email\n{label}: x\n```"
    for label in labels["to"]:
        email = f"\n{label}: a@b.co\nSubject: x\n```"
        assert emails_in_their_card(f"```{email}") == f"```email{email}"


def test_a_yes_and_a_no_without_labels_are_two_message_cards() -> None:
    from app.modules.chat.loose_drafts import draft_in_its_card

    reply = "**Yes:**\n```\nSure!\n```\n\n**No:**\n```\nSorry.\n```"
    asked = "reply to this: 'Hey, are you free for dinner on Saturday at 7?'"
    assert draft_in_its_card(reply, asked) == reply.replace(":**\n```", ":**\n```message")
