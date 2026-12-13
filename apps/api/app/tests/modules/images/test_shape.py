"""The shape a message asks its picture to be (the owner's long chat, 2026-12-13)."""

from __future__ import annotations

import pytest

from app.modules.images.shape import asked_shape


@pytest.mark.parametrize(
    ("text", "shape"),
    [
        ("make me a picture of a cat in scrubs, i want it as my lock screen", "9:16"),
        ("can you make it tall so it fits my phone screen tho", "9:16"),
        ("draw a sunset for my phone wallpaper", "9:16"),
        ("make it vertical", "9:16"),
        ("make a banner for my bake sale", "16:9"),
        ("a mountain landscape at dawn", "16:9"),
        ("make it wide for my desktop background", "16:9"),
        ("draw it in portrait mode", "3:4"),
        ("make me a square logo", "1:1"),
        ("a cute pfp of a frog", "1:1"),
        ("draw a cat wearing a hat", None),
        ("a portrait of my grandmother", None),
    ],
)
def test_asked_shape(text: str, shape: str | None) -> None:
    assert asked_shape(text) == shape
