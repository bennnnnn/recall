"""A shared link keeps each message as its reader sees it, and nothing of the account."""

from __future__ import annotations

from uuid import UUID

import pytest

from app.modules.sharing.snapshot import shared_messages

# Fixed ids: the parametrized test ids hold these strings, and every xdist worker must
# collect the same ids.
_PHOTO = f"[Image: /attachments/{UUID(int=1)}/file]"
_FILE = f"[File: /attachments/{UUID(int=2)}/file]"


def test_shared_messages_drop_system_rows_and_keep_user_and_reply_in_order() -> None:
    rows = [
        ("system", "secret instructions"),
        ("user", "What is 2 + 2?"),
        ("assistant", "It is **4**."),
    ]

    assert shared_messages(rows) == [
        {"role": "user", "content": "What is 2 + 2?"},
        {"role": "assistant", "content": "It is **4**."},
    ]


@pytest.mark.parametrize(
    "content, kept",
    [
        (f"Solve this\n{_PHOTO}", "Solve this\n[photo]"),
        (f"Read it\n{_FILE}\nSECRET extracted text\nmore text", "Read it\n[file]"),
        (f"{_PHOTO}\n{_PHOTO}", "[photo]\n[photo]"),
        (f"Both\n{_PHOTO}\n{_FILE}\nfile words", "Both\n[photo]\n[file]"),
        # A typed "[File a bug]" is the user's own words, not a marker.
        ("[File a bug] please", "[File a bug] please"),
    ],
)
def test_user_message_keeps_typed_words_and_marks_each_attachment(content: str, kept: str) -> None:
    assert shared_messages([("user", content)]) == [{"role": "user", "content": kept}]


def test_reply_keeps_cards_but_drops_control_fences_and_pictures() -> None:
    reply = (
        "Here you go.\n\n"
        f"{_PHOTO}\n\n"
        '```graph\n{"x": 1}\n```\n\n'
        '```sources\n[{"url": "https://example.com"}]\n```\n\n'
        '```reminder\n{"title": "call mum"}\n```\n\n'
        "```todo_link\nopen\n```\n"
    )

    [message] = shared_messages([("assistant", reply)])

    assert message["content"].startswith("Here you go.\n\n[photo]")
    assert "```graph" in message["content"]
    for hidden in ("sources", "reminder", "todo_link", "call mum", "/attachments/"):
        assert hidden not in message["content"]


def test_empty_messages_are_left_out() -> None:
    rows = [("user", "  "), ("assistant", "```sources\n[]\n```"), ("assistant", "Hi")]

    assert shared_messages(rows) == [{"role": "assistant", "content": "Hi"}]
