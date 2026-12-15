"""One rule for whether the prompt carries a photo (``chat.prompt_photos``)."""

from __future__ import annotations

from typing import Any

from app.modules.chat.prompt_photos import holds_a_photo, sends_a_photo

_PHOTO: dict[str, Any] = {
    "role": "user",
    "content": [
        {"type": "text", "text": "what is this?"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
    ],
}


def test_the_turns_own_photo_is_sent_and_held() -> None:
    assert sends_a_photo([_PHOTO]) and holds_a_photo([_PHOTO])


def test_an_earlier_photo_is_held_but_not_sent() -> None:
    messages = [
        _PHOTO,
        {"role": "assistant", "content": "A cat."},
        {"role": "user", "content": "and?"},
    ]
    assert holds_a_photo(messages) and not sends_a_photo(messages)


def test_no_photo_and_no_messages() -> None:
    assert not holds_a_photo(None) and not sends_a_photo([])
    assert not holds_a_photo([{"role": "system", "content": [{"type": "image_url"}]}])
